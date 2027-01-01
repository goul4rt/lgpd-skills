import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "extract_python_annotations.py"
PRISMA_SCRIPT = HERE / "extract-prisma-annotations.sh"

# O mesmo modelo nas duas linguagens: a saída tem de ser igual.
PRISMA = '''\
/// @lgpd:activity=a001
/// Customer records
/// @lgpd:sensitive=false
model Customer {
  id    Int    @id
  /// @lgpd:pii=direct
  /// Full legal name
  name  String
  email String @unique /// @lgpd:pii=direct
  /// @lgpd:pii=high
  cpf   String /// @lgpd:encrypted=true
  url   String @default("file:///x") /// @lgpd: category=system
}

model Order {
  id Int @id
}
'''
SQLALCHEMY = '''\
# @lgpd:activity=a001
# Customer records
# @lgpd:sensitive=false
class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    # @lgpd:pii=direct
    # Full legal name
    name: Mapped[str]
    email: Mapped[str] = mapped_column(unique=True)  # @lgpd:pii=direct
    # @lgpd:pii=high
    cpf: Mapped[str] = mapped_column(String(14))  # @lgpd:encrypted=true
    url: Mapped[str] = mapped_column(default="# @lgpd:fake")  # @lgpd: category=system


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
'''
DJANGO = '''\
# @lgpd:activity=a001
# Customer records
# @lgpd:sensitive=false
class Customer(models.Model):
    # @lgpd:pii=direct
    # Full legal name
    name = models.CharField(max_length=200)
    email = models.EmailField(unique=True)  # @lgpd:pii=direct
    # @lgpd:pii=high
    cpf = models.CharField(max_length=14)  # @lgpd:encrypted=true
    url = models.CharField(default="# @lgpd:fake")  # @lgpd: category=system

    class Meta:
        db_table = "customers"


class Order(models.Model):
    pass
'''


class ExtractorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, source, name="models.py"):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def run_script(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, encoding="utf-8"
        )

    def body(self, source):
        """Saída sem o cabeçalho (título e data); falha se houver aviso."""
        result = self.run_script(self.write(source))
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return result.stdout.splitlines()[5:]

    @unittest.skipUnless(shutil.which("bash") and sys.platform != "win32", "precisa de bash")
    def test_same_output_as_prisma_extractor(self):
        schema = self.write(PRISMA, "schema.prisma")
        prisma = subprocess.run(
            ["bash", str(PRISMA_SCRIPT), str(schema)], capture_output=True, encoding="utf-8", check=True
        )
        expected = prisma.stdout.splitlines()[5:]
        self.assertIn("  - cpf: /// @lgpd:encrypted=true", expected)
        for orm, source in {"sqlalchemy": SQLALCHEMY, "django": DJANGO}.items():
            with self.subTest(orm):
                self.assertEqual(self.body(source), expected)

    def test_model_annotation_positions(self):
        out = self.body(
            "@decorator\n"
            "class A(Base):  # @lgpd:activity=a1\n"
            '    """Doc."""\n'
            "    # @lgpd:activity=a2\n"
            '    __tablename__ = "a"\n'
        )
        self.assertEqual(out, ["## Model: A", "- /// @lgpd:activity=a1", "- /// @lgpd:activity=a2"])

    def test_annotation_around_decorator_and_bases(self):
        out = self.body(
            "@decorator\n"
            "# @lgpd:activity=a1\n"
            "class A(\n"
            "    # @lgpd:activity=a2\n"
            "    Base,\n"
            "    # @lgpd:activity=a3\n"
            "):\n"
            "    cpf: Mapped[str]\n"
        )
        self.assertEqual(out, ["## Model: A", *(f"- /// @lgpd:activity=a{i}" for i in (1, 2, 3))])

    def test_model_inside_function_and_if(self):
        out = self.body(
            "def create_models(db):\n"
            "    class User(db.Model):\n"
            "        cpf = db.Column(db.String)  # @lgpd:pii=high\n"
            "        if EXTRA:\n"
            "            # @lgpd:pii=direct\n"
            "            email = db.Column(db.String)\n"
        )
        self.assertEqual(out, ["## Model: User", "  - cpf: /// @lgpd:pii=high", "  - email: /// @lgpd:pii=direct"])

    def test_tag_without_clear_field_warns(self):
        bodies = {
            "core_table": '    __table__ = Table("a", meta,\n        Column("cpf", String),  # @lgpd:pii=high\n    )\n',
            "table_args": '    __table_args__ = (\n        Index("i", "cpf"),  # @lgpd:pii=high\n    )\n',
            "method": "    def load(self):\n        cpf = Column()  # @lgpd:pii=high\n",
        }
        for name, body in bodies.items():
            with self.subTest(name):
                result = self.run_script(self.write(f'class A(Base):\n    __tablename__ = "a"\n{body}'))
                self.assertNotIn("@lgpd:", result.stdout)
                self.assertIn("anotação fora", result.stderr)

    def test_annotation_inside_decorator_call_does_not_label_field(self):
        result = self.run_script(self.write(
            "@register(\n"
            "    # @lgpd:pii=high\n"
            '    name="a",\n'
            ")\n"
            "class A(Base):\n"
            "    cpf: Mapped[str]\n"
        ))
        self.assertNotIn("@lgpd:", result.stdout)
        self.assertIn(":2: anotação fora", result.stderr)

    def test_multiline_column_and_other_comment_before(self):
        out = self.body(
            "class A(Base):\n"
            "    cpf = Column(\n"
            "        String(14),  # @lgpd:pii=high\n"
            "        # @lgpd:encrypted=true\n"
            "        nullable=False,\n"
            "    )\n"
            "    email = sa.Column(sa.String)  # noqa: E501  # @lgpd:pii=direct\n"
        )
        self.assertEqual(out, [
            "## Model: A",
            "  - cpf: /// @lgpd:pii=high",
            "  - cpf: /// @lgpd:encrypted=true",
            "  - email: /// @lgpd:pii=direct",
        ])

    def test_sqlmodel_and_mixin(self):
        out = self.body(
            "class ContactMixin:\n"
            "    phone: Mapped[str]  # @lgpd:pii=direct\n"
            "class Hero(SQLModel, table=True):\n"
            "    name: str = Field(index=True)  # @lgpd:pii=direct\n"
        )
        self.assertIn("## Model: ContactMixin", out)
        self.assertIn("## Model: Hero", out)
        self.assertEqual(out.count("  - name: /// @lgpd:pii=direct"), 1)

    def test_django_custom_user_and_abstract_base(self):
        out = self.body(
            "class User(AbstractUser):\n"
            "    cpf = EncryptedCharField(max_length=14)  # @lgpd:pii=high\n"
            "class Patient(TimeStamped):\n"
            "    doctor = models.ForeignKey(\n"
            "        User,\n"
            "        on_delete=models.PROTECT,\n"
            "    )  # @lgpd:sensitive=true\n"
        )
        self.assertIn("  - cpf: /// @lgpd:pii=high", out)
        self.assertIn("  - doctor: /// @lgpd:sensitive=true", out)

    def test_django_project_base_with_imported_field(self):
        out = self.body(
            "class Patient(TimeStampedModel):\n"
            "    cpf = EncryptedCharField(max_length=14)  # @lgpd:pii=high\n"
            "class PatientForm(ModelForm):\n"
            "    cpf = CharField()\n"
            "class Payload(BaseModel):\n"
            "    cpf = Field()\n"
        )
        self.assertEqual(out, ["## Model: Patient", "  - cpf: /// @lgpd:pii=high"])

    def test_django_forms_and_serializers_are_not_models(self):
        path = self.write(
            "class UserForm(forms.Form):\n"
            "    cpf = forms.CharField()\n"
            "class UserSerializer(serializers.Serializer):\n"
            "    cpf = serializers.CharField()\n"
        )
        self.assertNotIn("## Model", self.run_script(path).stdout)

    def test_unattached_annotation_warns_instead_of_leaking(self):
        path = self.write(
            "class Payload(BaseModel):\n"
            "    cpf: str  # @lgpd:pii=high\n"
            "class A(Base):\n"
            '    __tablename__ = "a"\n'
            "    # @lgpd:pii=direct\n"
            "class B(Base):\n"
            '    __tablename__ = "b"\n'
        )
        result = self.run_script(path)
        self.assertNotIn("@lgpd:", result.stdout)
        self.assertIn(f"{path}:2:", result.stderr)
        self.assertIn(f"{path}:5:", result.stderr)

    def test_misspelled_tags_warn(self):
        wrong = ["@lgdp:pii=high", "@LGPD:pii=high", "@ lgpd:pii=high", "@lgpd pii=high", "lgpd:pii=high"]
        source = "class A(Base):\n" + "".join(
            f"    c{i}: Mapped[str]  # {tag}\n" for i, tag in enumerate(wrong)
        )
        result = self.run_script(self.write(source))
        self.assertNotIn("  - ", result.stdout)
        self.assertEqual(result.stderr.count("ignorada"), len(wrong), result.stderr)

    def test_tag_without_value_is_kept_and_warns(self):
        for tag in ("@lgpd:pii", "@lgpd:pii=", "@lgpd:", "@lgpd:pii=high @lgdp:encrypted=true"):
            with self.subTest(tag):
                result = self.run_script(self.write(f"class A(Base):\n    c: Mapped[str]  # {tag}\n"))
                self.assertIn(f"  - c: /// {tag}", result.stdout)
                self.assertIn(":2: etiqueta sem chave=valor", result.stderr)

    def test_ordinary_comments_and_strings_do_not_warn(self):
        out = self.body(
            "# LGPD: não expor o CPF\n"
            "class A(Base):\n"
            '    """Use @lgpd:pii=high nos campos."""\n'
            "    # contato: dpo@lgpdbrasil.com.br\n"
            '    c: Mapped[str] = mapped_column(default="@lgdp:pii=x")  # ver Art. 5º da LGPD\n'
        )
        self.assertEqual(out, ["## Model: A"])

    def test_directory_skips_virtualenv(self):
        model = 'class {0}(Base):\n    __tablename__ = "{0}"\n'
        self.write(model.format("User"), "app/user.py")
        self.write(model.format("Lib"), ".venv/lib/lib.py")
        out = self.run_script(self.dir).stdout
        self.assertIn("## Model: User", out)
        self.assertNotIn("Lib", out)

    @unittest.skipIf(sys.platform == "win32", "criar link simbólico exige permissão no Windows")
    def test_symlink_is_skipped_with_warning(self):
        outside = self.write(SQLALCHEMY, "outside.py")
        self.write("", "app/vazio.py")
        (self.dir / "app" / "link.py").symlink_to(outside)
        (self.dir / "app" / "pasta").symlink_to(self.dir, target_is_directory=True)
        result = self.run_script(self.dir / "app")
        self.assertNotIn("## Model", result.stdout)
        self.assertIn("link.py: link simbólico ignorado", result.stderr)
        self.assertIn("pasta: link simbólico ignorado", result.stderr)

    @unittest.skipIf(sys.platform == "win32" or os.geteuid() == 0, "precisa de pasta sem permissão de leitura")
    def test_unreadable_folder_fails_but_reads_the_others(self):
        self.write(SQLALCHEMY, "b.py")
        closed = self.write(SQLALCHEMY, "fechada/c.py").parent
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)
        result = self.run_script(self.dir)
        self.assertEqual(result.returncode, 1)
        self.assertIn("fechada: não foi possível ler", result.stderr)
        self.assertEqual(result.stdout.count("## Model: Customer"), 1)

    def test_unreadable_file_fails_but_reads_the_others(self):
        self.write("class A(models.Model:\n", "a.py")
        self.write("from app import models  # @lgpd:x=1\nx = " + "-" * 200_000 + "1", "aninhado.py")
        self.write("", "pasta.py/vazio.py")
        self.write(SQLALCHEMY, "b.py")
        result = self.run_script(self.dir)
        self.assertEqual(result.returncode, 1)
        self.assertIn("a.py: não foi possível ler", result.stderr)
        self.assertIn("aninhado.py: não foi possível ler", result.stderr)
        self.assertIn("## Model: Customer", result.stdout)

    def test_missing_path(self):
        self.assertEqual(self.run_script(self.dir / "nada").returncode, 1)


if __name__ == "__main__":
    unittest.main()
