from typing import Optional

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="FastAPI Study", version="0.1.0")


class Item(BaseModel):
    name: str
    price: float
    is_offer: bool = False


@app.get("/")
def read_root():
    return {"message": "Hello FastAPI"}


@app.get("/items/{item_id}")
def read_item(item_id: int, q: Optional[str] = None):
    return {"item_id": item_id, "q": q}


@app.post("/items")
def create_item(item: Item):
    return {"item": item, "message": f"{item.name} を受け取りました"}
