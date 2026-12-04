import { toApiError, type ApiError } from './api';
import { messageForError, stateForErrorCode, type StateKey } from './copy';

export interface UiProblem {
  code: string;
  /** 映射到的规格状态；为 null 时展示后端 error.message */
  state: StateKey | null;
  message: string;
}

export function problemFromError(error: unknown): UiProblem {
  const apiError: ApiError = toApiError(error);
  return {
    code: apiError.code,
    state: stateForErrorCode(apiError.code),
    message: messageForError(apiError.code, apiError.message),
  };
}

export function problemFromCode(code: string | null | undefined, backendMessage?: string | null): UiProblem {
  return {
    code: code ?? 'UNKNOWN',
    state: stateForErrorCode(code),
    message: messageForError(code, backendMessage),
  };
}
