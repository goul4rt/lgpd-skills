import logging

import bcrypt
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .analytics import track_login
from .db import get_session
from .models import User

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("app")

app = FastAPI()


class LoginRequest(BaseModel):
    email: str
    password: str


@app.post("/login")
def login(body: LoginRequest, session: Session = Depends(get_session)):
    user = session.scalar(select(User).where(User.email == body.email))
    if user is None or not bcrypt.checkpw(body.password.encode(), user.password_hash.encode()):
        raise HTTPException(status_code=401)

    logger.info("login ok user_id=%s cpf=%s email=%s", user.id, user.cpf, user.email)
    track_login(user)

    return {"id": user.id, "name": user.name}
