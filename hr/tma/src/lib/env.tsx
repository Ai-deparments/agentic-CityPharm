import { createContext, useContext } from "react";
import type { TelegramEnv } from "./telegram";

const EnvContext = createContext<TelegramEnv | null>(null);

export const EnvProvider = EnvContext.Provider;

export function useEnv(): TelegramEnv {
  const env = useContext(EnvContext);
  if (!env) throw new Error("EnvProvider is missing");
  return env;
}
