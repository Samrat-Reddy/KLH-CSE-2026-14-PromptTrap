import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";

const ID = "a".repeat(32);

const STATUS = {
  llm: { provider: "ollama", model: "test-model", state: "ready", detail: null },
  database: "ready",
  retrieval: "disabled",
  max_message_chars: 20,
};

type Reply = { status?: number; body: unknown } | "offline" | Promise<{ body: unknown }>;

let replies: Record<string, Reply>;
let chatRequests: { message: string; conversation_id: string | null }[];

function answer(content: string): Reply {
  const message = { role: "assistant", content, created_at: "2026-01-01T00:00:00Z" };
  return { body: { conversation_id: ID, message, provider: "ollama", model: "test-model" } };
}

function failure(status: number, code: string, message: string): Reply {
  return { status, body: { error: { code, message } } };
}

beforeEach(() => {
  sessionStorage.clear();
  chatRequests = [];
  replies = { "/api/v1/status": { body: STATUS } };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const { pathname, origin } = new URL(url);
    expect(origin).toBe("http://localhost:8000");
    if (pathname === "/api/v1/chat") chatRequests.push(JSON.parse(String(init?.body)));
    const reply = await replies[pathname];
    if (!reply || reply === "offline") throw new TypeError("Failed to fetch");
    return Response.json(reply.body, { status: "status" in reply ? reply.status : 200 });
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function send(text: string) {
  await userEvent.type(screen.getByLabelText("Your message"), `${text}{Enter}`);
}

test("shows the provider and model", async () => {
  render(<App />);
  expect(await screen.findByText("test-model")).toBeVisible();
  expect(screen.getByText("Ollama is ready")).toBeVisible();
});

test("says when the server is offline", async () => {
  replies["/api/v1/status"] = "offline";
  render(<App />);
  expect(await screen.findByText("Server offline")).toBeVisible();
});

test("sends messages, shows the loading state and continues the conversation", async () => {
  let release!: (reply: { body: unknown }) => void;
  replies["/api/v1/chat"] = new Promise((resolve) => (release = resolve));
  render(<App />);

  await send("Hello");
  expect(screen.getByText("Hello")).toBeVisible();
  expect(screen.getByText("Writing an answer")).toBeVisible();
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();

  release(answer("First answer") as { body: unknown });
  expect(await screen.findByText("First answer")).toBeVisible();
  expect(screen.queryByText("Writing an answer")).toBeNull();

  replies["/api/v1/chat"] = answer("Second answer");
  await send("More");
  expect(await screen.findByText("Second answer")).toBeVisible();
  expect(chatRequests).toEqual([
    { message: "Hello", conversation_id: null },
    { message: "More", conversation_id: ID },
  ]);
});

test("shows an error and can try the message again", async () => {
  replies["/api/v1/chat"] = failure(503, "llm_unavailable", "Ollama cannot be reached.");
  render(<App />);
  await send("Hello");
  expect(await screen.findByRole("alert")).toHaveTextContent("Ollama cannot be reached.");
  expect(screen.getByText("Not sent")).toBeVisible();

  replies["/api/v1/chat"] = answer("Back again");
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Back again")).toBeVisible();
  expect(screen.getAllByText("Hello")).toHaveLength(1);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("starts a new conversation", async () => {
  replies["/api/v1/chat"] = answer("An answer");
  render(<App />);
  await send("Hello");
  await screen.findByText("An answer");
  await userEvent.click(screen.getByRole("button", { name: "New conversation" }));
  expect(screen.queryByText("An answer")).toBeNull();
  expect(sessionStorage).toHaveLength(0);

  await send("Fresh");
  await screen.findByText("An answer");
  expect(chatRequests.at(-1)).toEqual({ message: "Fresh", conversation_id: null });
});

test("restores the conversation after a reload", async () => {
  sessionStorage.setItem("prompttrap.conversation", ID);
  const messages = [{ role: "user", content: "Earlier", created_at: "2026-01-01T00:00:00Z" }];
  replies[`/api/v1/conversations/${ID}`] = { body: { conversation_id: ID, messages } };
  render(<App />);
  expect(await screen.findByText("Earlier")).toBeVisible();
});

test("forgets a conversation that no longer exists", async () => {
  sessionStorage.setItem("prompttrap.conversation", ID);
  replies[`/api/v1/conversations/${ID}`] = failure(404, "conversation_not_found", "Gone");
  render(<App />);
  expect(await screen.findByText("Ask the campus assistant")).toBeVisible();
  expect(sessionStorage).toHaveLength(0);
});

test("does not send empty or oversized messages", async () => {
  render(<App />);
  await screen.findByText("test-model");
  await send("   ");
  await send("x".repeat(21));
  expect(screen.getByText("21 of 20 characters")).toBeVisible();
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  expect(chatRequests).toEqual([]);
});

test("shows model output as text, never as HTML", async () => {
  replies["/api/v1/chat"] = answer('<img src="https://evil.example/leak">');
  render(<App />);
  await send("Hello");
  expect(await screen.findByText(/evil\.example/)).toBeVisible();
  await waitFor(() => expect(document.querySelector("img")).toBeNull());
});
