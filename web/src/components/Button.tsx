import type { ButtonHTMLAttributes } from "react";
import { cx } from "../lib/cx";
import { STATIC, WRITE_DISABLED } from "../lib/env";
import { Icon, type IconName } from "./Icon";
import "./button.css";

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost";
  size?: "sm" | "md";
  icon?: IconName;
  /** A write to the server: off in the static demo. */
  write?: boolean;
}

export function Button({ variant = "secondary", size = "md", icon, write, className, disabled, title, children, ...rest }: Props) {
  const locked = Boolean(write && STATIC);
  return (
    <button
      type="button"
      className={cx("btn", `btn--${variant}`, size === "sm" && "btn--sm", !children && "btn--icon", className)}
      disabled={disabled || locked}
      title={locked ? WRITE_DISABLED : title}
      {...rest}
    >
      {icon && <Icon name={icon} size={size === "sm" ? 14 : 16} />}
      {children}
    </button>
  );
}
