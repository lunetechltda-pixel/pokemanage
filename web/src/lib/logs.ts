import { call } from "./admin";

export interface LogEvent {
  ts: number;
  text: string;
  source: string;
  account: string;
  nick: string;
}

export const logsApi = {
  get: () => call<{ events: LogEvent[] }>("GET", "/api/logs?limit=200"),
};
