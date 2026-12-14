import { numId } from "./actions";
import { call } from "./admin";

export type CaptureMode = "all" | "only" | "except";
export interface CaptureFilterData {
  mode: CaptureMode;
  species: string[];
  suggestions: string[];
}

export const captureFilterApi = {
  get: (accId: string) => call<CaptureFilterData>("GET", `/api/accounts/${numId(accId)}/capture-filter`),
  save: (accId: string, mode: CaptureMode, species: string[]) =>
    call<{ ok: boolean }>("PUT", `/api/accounts/${numId(accId)}/capture-filter`, { mode, species }),
};
