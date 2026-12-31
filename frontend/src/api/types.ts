/** These mirror the backend's schemas in backend/app/schemas. */

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

export interface ChatResponse {
  conversation_id: string;
  message: ChatMessage;
  provider: string;
  model: string;
}

export interface ConversationResponse {
  conversation_id: string;
  messages: ChatMessage[];
}

export interface StatusResponse {
  llm: {
    provider: string;
    model: string | null;
    state: "ready" | "not_configured" | "unavailable";
    detail: string | null;
  };
  database: "ready" | "unavailable";
  retrieval: "disabled";
  max_message_chars: number;
}
