import { api } from "../api/client";
import type { Profile } from "../api/types";

let cached: Promise<Profile> | null = null;

/** The profile, fetched once per page load; a save calls `forgetProfile`. */
export const profileOnce = () => (cached ??= api.profile().catch((e) => ((cached = null), Promise.reject(e))));

export const forgetProfile = () => {
  cached = null;
};
