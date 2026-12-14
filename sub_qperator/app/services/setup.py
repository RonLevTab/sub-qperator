"""The client's setup: the profile, its outputs and their templates, and the app's settings."""

from __future__ import annotations

from collections.abc import Callable

from jinja2 import TemplateSyntaxError

from sub_qperator.app.models import AppSettings
from sub_qperator.app.repositories.files import SetupFiles
from sub_qperator.app.repositories.orders import OrderRepo
from sub_qperator.app.repositories.settings import SettingsRepo
from sub_qperator.app.schemas import ProfileOut, TemplateOut
from sub_qperator.app.shared.errors import BadTemplate, FieldError, Invalid, NotFound, unique_names
from sub_qperator.engine.prompt import field_list
from sub_qperator.files import plain_name
from sub_qperator.profile import profile_hash
from sub_qperator.render.custom import environment
from sub_qperator.types import OutputDef, Profile


class Setup:
    def __init__(self, *, files: SetupFiles, settings: SettingsRepo, orders: OrderRepo,
                 wake: Callable[[], None]) -> None:
        self.files = files
        self.settings_repo = settings
        self.orders = orders
        self.wake = wake

    def profile(self) -> ProfileOut:
        profile = self.files.profile()
        return ProfileOut(profile=profile, hash=profile_hash(profile))

    def profile_yaml(self) -> str:
        return self.files.profile_yaml()

    def put_profile(self, profile: Profile) -> ProfileOut:
        if not plain_name(f"{profile.order_no_prefix}1001"):  # an order number names its outputs folder
            raise Invalid("The order number prefix may hold letters, digits, '.', '_' and '-' only.",
                          [FieldError(("body", "order_no_prefix"), "Not usable in a file name.")])
        before = self.files.profile()
        self.files.save_profile(profile)
        warnings = [f"The table file {t.file} of {t.name} is not uploaded yet."
                    for t in profile.tables if not self.files.table_path(t.file).exists()]
        if field_list(before) != field_list(profile) or before.tables != profile.tables:
            warnings.append("The fields or tables changed, so the cached prefix changes: the next mail is read "
                            "at the full input price once, and later mails are cached again.")
        return ProfileOut(profile=profile, hash=profile_hash(profile), warnings=warnings)

    def outputs(self) -> list[OutputDef]:
        return self.files.profile().outputs

    def put_outputs(self, outputs: list[OutputDef]) -> list[OutputDef]:
        unique_names([o.name for o in outputs], "Output")
        profile = self.files.profile().model_copy(update={"outputs": outputs})
        self.files.save_profile(profile)
        return profile.outputs

    def templates(self) -> list[str]:
        return self.files.template_names()

    def template(self, name: str) -> TemplateOut:
        text = self.files.template(name)
        if text is None:
            raise NotFound(f"No template named {name!r}.")
        return TemplateOut(name=name, text=text)

    def put_template(self, name: str, text: str) -> TemplateOut:
        if not plain_name(name):
            raise Invalid("A template's name is a plain file name.", [FieldError(("path", "name"), "Not a file name.")])
        try:
            environment(self.files.templates, xml=False).parse(text)
        except TemplateSyntaxError as exc:
            raise BadTemplate(exc.message or "The template does not compile.", exc.lineno) from exc
        self.files.save_template(name, text)
        return TemplateOut(name=name, text=text)

    def settings(self) -> AppSettings:
        return self.settings_repo.get()

    def put_settings(self, settings: AppSettings) -> AppSettings:
        """Save the settings; a raised budget sends the orders it held back to the queue."""
        before = self.settings_repo.get()
        self.settings_repo.put(settings)
        if settings.budget_cap_usd > before.budget_cap_usd and self.orders.requeue_all(
            "held", "The budget was raised, so the order is read."
        ):
            self.wake()
        return settings
