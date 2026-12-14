"""Thin routers: validate the request, call one service function, answer with a response model."""

from sub_qperator.app.routes import changes, health, hooks, mails, oauth, orders, results, rules, setup, usage

ROUTERS = [health.router, mails.router, hooks.router, orders.router, setup.router, usage.router, results.router,
           changes.router, oauth.router, rules.router]
