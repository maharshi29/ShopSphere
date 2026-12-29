"""Loopback-only synthetic catalogue mix. Enable writes on a disposable seed."""

import itertools
import os
import uuid

from dotenv import dotenv_values
from locust import HttpUser, between, task

users = itertools.count()


class Store(HttpUser):
    wait_time = between(0.12, 0.35)

    def on_start(self):
        assert self.host in ("http://127.0.0.1:8000", "http://127.0.0.1:8001")
        self.i = next(users) % 100 + 1
        self.write = os.getenv("SHOP_WRITES") == "1"
        if self.write:
            email = "admin" if self.i == 1 else "buyer" + str(self.i)
            res = self.client.post(
                "/api/v1/auth/login",
                json=dict(
                    email=email + "@example.com",
                    password=dotenv_values(".env")["DEMO_PASSWORD"],
                ),
            )
            self.client.headers["Authorization"] = (
                "Bearer " + res.json()["access_token"]
            )

    @task(4)
    def browse(self):
        self.client.get("/api/v1/products")

    @task(3)
    def search(self):
        self.client.get("/api/v1/products?q=laptop")

    @task(2)
    def detail(self):
        self.client.get("/api/v1/products/3")

    @task
    def buy(self):
        if not self.write:
            return
        if self.i == 1:
            self.client.get("/api/v1/admin/analytics")
        else:
            self.client.get("/api/v1/orders")
            self.client.post("/api/v1/cart/items", json=dict(variant=self.i, qty=1))
            self.client.get("/api/v1/cart")
            result = self.client.post(
                "/api/v1/checkout",
                headers={"Idempotency-Key": uuid.uuid4().hex},
                json={"address": self.i},
            )
            if result.ok:
                self.client.post(
                    f"/api/v1/orders/{result.json()['id']}/cancel", name="cancel"
                )
