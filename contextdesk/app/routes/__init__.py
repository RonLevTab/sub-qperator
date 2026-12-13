"""Thin routers: validate the request, call one service function, answer with a response model."""

from contextdesk.app.routes import changes, health, hooks, mails, orders, results, setup, usage

ROUTERS = [health.router, mails.router, hooks.router, orders.router, setup.router, usage.router, results.router,
           changes.router]
