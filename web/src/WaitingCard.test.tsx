// The waiting card (docs/design/ui.md, The waiting card): a tab per agent with open
// questions and per open gate, the picks of an agent's tab sent together, the gate's panel,
// the card expanded within its page. Its place in the chat and on Needs you: Chat.test.tsx,
// NeedsYou.test.tsx.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { GateInfo, MessageInfo, RecommendationInfo, RunInfo } from "./api";
import { avatar } from "./FeedRow";
import { columnWidth, FakeEventSource, FakeResizeObserver, FakeScreen } from "./fakes";
import { Live, LiveContext } from "./live";
import { WAITING_MIN } from "./prefs";
import { sendQuote, takePending } from "./quotes";
import { TOOLTIP_DELAY_MS } from "./Tooltip";
import { runColours } from "./Team";
import { WaitingCard, waitingTabs, type Fold, type Focus } from "./WaitingCard";

function question(id: number, from: string, more: Partial<MessageInfo> = {}): MessageInfo {
  return {
    id,
    from,
    to: "human",
    kind: "question",
    summary: `Question ${id}?`,
    body: "",
    state: "delivered",
    choices: ["short", "long"],
    free_answer: true,
    question_state: "open",
    answered_by: null,
    reply_to: null,
    choice: null,
    reply_state: null,
    attachments: [],
    created_at: `2026-10-03T12:00:${String(id).padStart(2, "0")}.000Z`,
    recommendation: null,
    ...more,
  };
}

function gate(id: number, run: string, created_at: string, more: Partial<GateInfo> = {}): GateInfo {
  return {
    id,
    run,
    state: "design_ok",
    kind: "approval",
    question: "Approve the design?",
    options: ["approve", "reject"],
    note: "design ready",
    note_body: "",
    attachments: [],
    reads: [],
    answer: null,
    comment: "",
    answered_by: null,
    created_at,
    answered_at: null,
    closed_by_event: null,
    answer_attachments: [],
    problem: null,
    note_by: null,
    recommendation: null,
    ...more,
  };
}

function run(name: string): RunInfo {
  return { name } as RunInfo;
}

type Props = {
  questions: MessageInfo[];
  gates?: GateInfo[];
  runs?: RunInfo[] | null;
  stopped?: boolean;
  focus?: Focus;
  at?: string; // the address, the session's Activity tab by default
  chat?: { feed: number | null; height?: number | null; loaded: boolean }; // in a session's chat (none on Needs you)
  onFold?: (fold: Fold | null) => void;
};

const IN_CHAT = { feed: null, loaded: true };

let posted: { path: string; body: unknown }[] = [];
let answer: { status: number; body: unknown } = { status: 200, body: { result: "sent" } };
// The human's files: the server's limits, each upload by its file name, those refused.
const LIMITS = {
  extensions: { png: "image/png", log: "text/plain" },
  text_types: [],
  agent_images: ["image/png"],
  max_size: 1000,
  max_files: 2,
  image_limit: 500,
  image_max_side: 8000,
  max_message: 20,
  max_title: 80,
};
let uploads: string[] = [];
let refusedUploads: Record<string, string> = {};
const made: string[] = [];
const revoked: string[] = [];

beforeEach(() => {
  localStorage.clear();
  posted = [];
  uploads = [];
  refusedUploads = {};
  made.length = 0;
  revoked.length = 0;
  answer = { status: 200, body: { result: "sent" } };
  FakeEventSource.all = [];
  vi.stubGlobal("EventSource", FakeEventSource);
  let thumbs = 0;
  vi.stubGlobal(
    "URL",
    Object.assign(URL, {
      createObjectURL: () => {
        const url = `blob:thumb-${++thumbs}`;
        made.push(url);
        return url;
      },
      revokeObjectURL: (url: string) => revoked.push(url),
    }),
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path === "/api/limits") return new Response(JSON.stringify(LIMITS));
      const url = new URL(path, "http://lado");
      if (init?.method === "POST" && url.pathname.endsWith("/artifacts")) {
        const name = url.searchParams.get("file_name")!;
        uploads.push(name);
        if (refusedUploads[name]) return new Response(JSON.stringify({ detail: refusedUploads[name] }), { status: 500 });
        return new Response(JSON.stringify({ full_name: name.replace(/\.(\w+)$/, "-1a2b3c4d.$1") }));
      }
      if (init?.method === "POST") {
        posted.push({ path, body: JSON.parse(String(init.body)) });
        return new Response(JSON.stringify(answer.body), { status: answer.status });
      }
      return new Response("[]");
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function Card(props: Props) {
  const [live] = useState(() => new Live());
  return (
    <LiveContext.Provider value={live}>
      <MemoryRouter initialEntries={[props.at ?? "/sessions/s/activity"]}>
        <WaitingCard
          session="s"
          questions={props.questions}
          gates={props.gates ?? []}
          runs={props.runs === undefined ? [] : props.runs}
          stopped={props.stopped ?? false}
          focus={props.focus ?? null}
          chat={props.chat}
          onFold={props.onFold}
        />
      </MemoryRouter>
    </LiveContext.Provider>
  );
}

const show = (props: Props) => render(<Card {...props} />);
const card = () => screen.getByRole("region", { name: "What waits for you in s" });
const isExpanded = () => card().classList.contains("expanded");
const tab = (name: string) => within(card()).getByRole("tab", { name });
const selected = () => within(card()).getAllByRole("tab").filter((one) => one.getAttribute("aria-selected") === "true");
const send = () => within(card()).getByRole("button", { name: /^Send / }) as HTMLButtonElement;

test("three things wait: a tab per agent and per gate, in the order their first item was asked; the first shown", () => {
  const questions = [question(12, "supervisor"), question(13, "supervisor"), question(16, "developer")];
  const gates = [gate(1, "task/lad-27", "2026-10-03T12:00:14.000Z")];
  expect(waitingTabs(questions, gates).map((one) => one.key)).toEqual(["agent:supervisor", "gate:1", "agent:developer"]);
  show({ questions, gates });
  const tabs = within(card()).getAllByRole("tab");
  expect(tabs).toEqual([tab("supervisor 2"), tab("task/lad-27 1"), tab("developer 1")]);
  expect(selected()).toEqual([tab("supervisor 2")]);
  expect(within(card()).getByRole("tabpanel").getAttribute("aria-labelledby")).toBe(tab("supervisor 2").id);
});

test("nothing waits: no card", () => {
  const { container } = show({ questions: [] });
  expect(container.textContent).toBe("");
});

test("the colours of an agent and a run: the avatar's letter and colour, the Flows icon and a dashed top in the run's", () => {
  const runs = [run("task/lad-28"), run("task/lad-27")];
  show({ questions: [question(5, "developer")], gates: [gate(1, "task/lad-27", "2026-10-03T12:00:06.000Z")], runs });
  const developer = tab("developer 1");
  expect(developer.dataset.kind).toBe("agent");
  expect(developer.querySelector(".waiting-tab-avatar")?.textContent).toBe("D");
  expect(developer.style.getPropertyValue("--who")).toBe(`var(--avatar-${avatar("developer").colour})`);
  expect(developer.querySelector(".waiting-tab-count")?.textContent).toBe("1");
  const flow = tab("task/lad-27 1");
  expect(flow.dataset.kind).toBe("gate");
  expect(flow.querySelector(".waiting-tab-flow svg")).toBeTruthy();
  expect(flow.style.getPropertyValue("--who")).toBe(`var(--run-${runColours(runs).get("task/lad-27")})`);
});

test("before the runs load, a gate's tab is grey", () => {
  show({ questions: [], gates: [gate(1, "task/lad-27", "2026-10-03T12:00:06.000Z")], runs: null });
  expect(tab("task/lad-27 1").style.getPropertyValue("--who")).toBe("var(--line)");
});

test("a click shows a tab; a new question meanwhile adds to its tab and switches nothing; an emptied tab gives way to the first", () => {
  const first = [question(5, "supervisor"), question(6, "developer")];
  const view = show({ questions: first });
  fireEvent.click(tab("developer 1"));
  expect(selected()).toEqual([tab("developer 1")]);
  view.rerender(<Card questions={[...first, question(7, "supervisor")]} />);
  expect(selected()).toEqual([tab("developer 1")]);
  expect(tab("supervisor 2")).toBeTruthy();
  view.rerender(<Card questions={[question(5, "supervisor"), question(7, "supervisor")]} />);
  expect(selected()).toEqual([tab("supervisor 2")]);
});

test("until the human picks a tab the first one shows, also when an older item loads after the others", () => {
  const questions = [question(5, "supervisor")];
  const view = show({ questions });
  expect(selected()).toEqual([tab("supervisor 1")]);
  // The session's gates load after what waits: the gate, older, comes first.
  view.rerender(<Card questions={questions} gates={[gate(1, "ship/x", "2026-10-03T12:00:01.000Z")]} />);
  expect(selected()).toEqual([tab("ship/x 1")]);
});

test("two questions, one answered: Send is off and says how many are answered; a choice unpicks on a second click", () => {
  show({ questions: [question(5, "supervisor"), question(6, "supervisor")] });
  const [one, two] = within(card()).getAllByRole("listitem");
  expect(one.querySelector(".waiting-question-n")?.textContent).toBe("1.");
  expect(send().textContent).toBe("Send 2 answers to supervisor");
  expect(send().disabled).toBe(true);
  expect(within(card()).getByText("0 of 2 answered")).toBeTruthy();
  fireEvent.click(within(one).getByRole("button", { name: "short" }));
  expect(within(one).getByRole("button", { name: "short" }).getAttribute("aria-pressed")).toBe("true");
  expect(within(card()).getByText("1 of 2 answered")).toBeTruthy();
  expect(send().disabled).toBe(true);
  fireEvent.click(within(one).getByRole("button", { name: "short" }));
  expect(within(one).getByRole("button", { name: "short" }).getAttribute("aria-pressed")).toBe("false");
  expect(within(card()).getByText("0 of 2 answered")).toBeTruthy();
  fireEvent.click(within(two).getByRole("button", { name: "Skip" }));
  expect(within(card()).getByText("1 of 2 answered")).toBeTruthy();
});

test("all answered: a choice, Other… with own words, a Skip with a comment; one request with the tab's replies", async () => {
  show({ questions: [question(5, "supervisor"), question(6, "supervisor"), question(7, "supervisor")] });
  const [one, two, three] = within(card()).getAllByRole("listitem");
  fireEvent.click(within(one).getByRole("button", { name: "short" }));
  fireEvent.click(within(two).getByRole("button", { name: "Other…" }));
  const own = within(two).getByRole("textbox", { name: "Your own answer" });
  expect(document.activeElement).toBe(own);
  expect(send().disabled).toBe(true); // blank own words do not count
  fireEvent.change(own, { target: { value: "main, then rebase" } });
  fireEvent.click(within(three).getByRole("button", { name: "Skip" }));
  fireEvent.change(within(three).getByRole("textbox", { name: "Why you skip it (optional)" }), { target: { value: "later" } });
  expect(within(card()).queryByText(/of 3 answered/)).toBeNull();
  expect(send().disabled).toBe(false);
  fireEvent.click(send());
  await waitFor(() =>
    expect(posted).toEqual([
      {
        path: "/api/sessions/s/answers",
        body: {
          answers: [
            { question: 5, choice: "short", skip: false },
            { question: 6, text: "main, then rebase", skip: false },
            { question: 7, skip: true, text: "later" },
          ],
        },
      },
    ]),
  );
});

test("a choice, Other… and Skip exclude each other; a skip without a comment sends no text", async () => {
  show({ questions: [question(5, "w1")] });
  const item = within(card()).getByRole("tabpanel");
  expect(item.querySelector(".waiting-question-n")).toBeNull(); // one question: no number
  fireEvent.click(within(item).getByRole("button", { name: "short" }));
  fireEvent.click(within(item).getByRole("button", { name: "Other…" }));
  expect(within(item).getByRole("button", { name: "short" }).getAttribute("aria-pressed")).toBe("false");
  fireEvent.click(within(item).getByRole("button", { name: "Skip" }));
  expect(within(item).getByRole("button", { name: "Other…" }).getAttribute("aria-pressed")).toBe("false");
  expect(within(item).queryByRole("textbox", { name: "Your own answer" })).toBeNull();
  fireEvent.click(send());
  expect(send().textContent).toBe("Send answer to w1");
  await waitFor(() => expect(posted).toEqual([{ path: "/api/sessions/s/answers", body: { answers: [{ question: 5, skip: true }] } }]));
});

test("typing keeps the focus and every character", () => {
  show({ questions: [question(5, "w1")] });
  fireEvent.click(within(card()).getByRole("button", { name: "Other…" }));
  const field = within(card()).getByRole("textbox", { name: "Your own answer" }) as HTMLTextAreaElement;
  fireEvent.change(field, { target: { value: "m" } });
  fireEvent.change(field, { target: { value: "ma" } });
  expect(document.activeElement).toBe(field);
  expect((within(card()).getByRole("textbox", { name: "Your own answer" }) as HTMLTextAreaElement).value).toBe("ma");
});

// A field's height by its text, jsdom having no layout: its scrollHeight `content`, its
// line 20 pixels (the rule's own when the style has none) and no padding.
function grows(field: HTMLTextAreaElement, content: number, value: string) {
  Object.defineProperty(field, "scrollHeight", { configurable: true, get: () => content });
  fireEvent.change(field, { target: { value } });
  return [field.style.height, field.style.overflowY];
}

test("an own answer, a skip's comment and a gate's comment grow with their text from 1 line to 8, then scroll", () => {
  show({
    chat: IN_CHAT,
    questions: [question(5, "w1"), question(6, "w1")],
    gates: [gate(1, "task/lad-27", "2026-10-03T12:00:06.000Z")],
  });
  const [one, two] = within(card()).getAllByRole("listitem");
  fireEvent.click(within(one).getByRole("button", { name: "Other…" }));
  const own = within(one).getByRole("textbox", { name: "Your own answer" }) as HTMLTextAreaElement;
  expect(grows(own, 20, "short")).toEqual(["20px", "hidden"]);
  expect(grows(own, 60, "three\nlines")).toEqual(["60px", "hidden"]);
  expect(grows(own, 400, "many\nlines\n".repeat(10))).toEqual(["160px", "auto"]);
  fireEvent.click(within(two).getByRole("button", { name: "Skip" }));
  const skip = within(two).getByRole("textbox", { name: "Why you skip it (optional)" }) as HTMLTextAreaElement;
  expect(grows(skip, 400, "many\nlines\n".repeat(10))).toEqual(["160px", "auto"]);
  fireEvent.click(tab("task/lad-27 1"));
  const comment = within(card()).getByRole("textbox", { name: "Comment for the next step (optional)" }) as HTMLTextAreaElement;
  expect(grows(comment, 20, "fine")).toEqual(["20px", "hidden"]);
  expect(grows(comment, 400, "many\nlines\n".repeat(10))).toEqual(["160px", "auto"]);
  fireEvent.click(iconButton("Expand the card")); // expanded, the same
  const wide = within(card()).getByRole("textbox", { name: "Comment for the next step (optional)" }) as HTMLTextAreaElement;
  expect(grows(wide, 400, "more\nlines\n".repeat(10))).toEqual(["160px", "auto"]);
});

test("a gate's comment is named in full; a narrow window's placeholder is shorter", () => {
  new FakeScreen("fine", 600, 800);
  show({ questions: [], gates: [gate(1, "ship/x", "2026-10-03T12:00:06.000Z")], chat: IN_CHAT });
  const comment = within(card()).getByRole("textbox", { name: "Comment for the next step (optional)" }) as HTMLTextAreaElement;
  expect(comment.placeholder).toBe("Comment (optional)");
  cleanup();
  FakeScreen.computer();
  show({ questions: [], gates: [gate(1, "ship/x", "2026-10-03T12:00:06.000Z")], chat: IN_CHAT });
  expect((within(card()).getByRole("textbox", { name: "Comment for the next step (optional)" }) as HTMLTextAreaElement).placeholder).toBe(
    "Comment for the next step (optional)",
  );
});

function given(choice: string | null, text = "Long: the short one loses data"): RecommendationInfo {
  return { state: "given", text, choice, disagrees: false, by: "w1", at: "2026-10-03T12:01:00.000Z" };
}

test("the supervisor's recommendation shows on its question, its choice picked ahead; the human can unpick or change it", async () => {
  show({
    questions: [
      question(5, "w1", { recommendation: given("long") }),
      question(6, "w1", { recommendation: given(null, "Port 8123: 8080 is taken") }),
      question(7, "w1", { recommendation: { ...given(null), state: "asked", text: "" } }),
    ],
  });
  const [one, two, three] = within(card()).getAllByRole("listitem");
  expect(within(one).getByRole("note", { name: "Supervisor's recommendation" }).textContent).toContain("the short one loses data");
  expect(within(two).getByRole("note", { name: "Supervisor's recommendation" }).textContent).toContain("8080 is taken");
  expect(three.textContent).toContain("Supervisor is preparing a recommendation…");
  expect(within(one).getByRole("button", { name: "long" }).getAttribute("aria-pressed")).toBe("true");
  expect(within(two).getAllByRole("button").filter((b) => b.getAttribute("aria-pressed") === "true")).toEqual([]);
  expect(within(card()).getByText("1 of 3 answered")).toBeTruthy();
  fireEvent.click(within(one).getByRole("button", { name: "long" })); // unpicked: stays unpicked
  expect(within(one).getByRole("button", { name: "long" }).getAttribute("aria-pressed")).toBe("false");
  expect(within(card()).getByText("0 of 3 answered")).toBeTruthy();
  fireEvent.click(within(one).getByRole("button", { name: "short" }));
  fireEvent.click(within(two).getByRole("button", { name: "Skip" }));
  fireEvent.click(within(three).getByRole("button", { name: "Skip" }));
  fireEvent.click(send());
  await waitFor(() =>
    expect(posted[0]?.body).toEqual({
      answers: [
        { question: 5, choice: "short", skip: false },
        { question: 6, skip: true },
        { question: 7, skip: true },
      ],
    }),
  );
});

test("the recommended choice is sent as it is when the human leaves it; a recommendation that comes later picks it then", async () => {
  const { rerender } = show({ questions: [question(5, "w1", { recommendation: { ...given(null), state: "asked", text: "" } })] });
  expect(send().disabled).toBe(true);
  rerender(<Card questions={[question(5, "w1", { recommendation: given("short") })]} />);
  expect(within(card()).getByRole("button", { name: "short" }).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(send());
  await waitFor(() => expect(posted[0]?.body).toEqual({ answers: [{ question: 5, choice: "short", skip: false }] }));
});

test("a recommended choice the question does not have picks nothing", () => {
  show({ questions: [question(5, "w1", { recommendation: given("maybe") })] });
  expect(within(card()).getAllByRole("button").filter((b) => b.getAttribute("aria-pressed") === "true")).toEqual([]);
  expect(send().disabled).toBe(true);
});

test("a question that takes no own answer has its choices and Skip, no Other…", () => {
  show({ questions: [question(5, "w1", { free_answer: false })] });
  const buttons = within(within(card()).getByRole("group", { name: "Choices" })).getAllByRole("button");
  expect(buttons.map((one) => one.textContent)).toEqual(["short", "long", "Skip"]);
});

test("a question without choices shows its field at once, no Other…; it counts with words, and Skip turns it to a skip and back", async () => {
  show({ questions: [question(5, "w1", { summary: "What should the welcome e-mail say?", choices: [] })] });
  const field = () => within(foot()).queryByRole("textbox", { name: "Your answer to: What should the welcome e-mail say?" }) as HTMLTextAreaElement | null;
  expect(field()!.placeholder).toBe("Your answer");
  expect(document.activeElement).not.toBe(field()); // shown at once, it takes no focus
  const group = within(foot()).getByRole("group", { name: "Choices" });
  expect(within(group).getAllByRole("button").map((one) => one.textContent)).toEqual(["Skip"]);
  expect(send().disabled).toBe(true);
  fireEvent.change(field()!, { target: { value: "Welcome aboard" } });
  expect(send().disabled).toBe(false);
  fireEvent.click(within(group).getByRole("button", { name: "Skip" }));
  expect(field()).toBeNull();
  expect((within(foot()).getByRole("textbox", { name: "Why you skip it (optional)" }) as HTMLTextAreaElement).value).toBe("Welcome aboard");
  fireEvent.click(within(group).getByRole("button", { name: "Skip" }));
  expect(field()!.value).toBe("Welcome aboard");
  fireEvent.click(send());
  await waitFor(() => expect(posted[0]?.body).toEqual({ answers: [{ question: 5, text: "Welcome aboard", skip: false }] }));
});

test("a question's details are Markdown and its attachments chips", () => {
  const attachment = {
    artifact: "a1",
    record: "r1",
    full_name: "plan",
    name: "plan",
    scope: "",
    title: "",
    media_type: "text/markdown",
    size: 10,
    changed: false,
    hash: "h",
  };
  show({ questions: [question(5, "w1", { body: "Pick **one**.", attachments: [attachment] as MessageInfo["attachments"] })] });
  expect(within(card()).getByText("one").tagName).toBe("STRONG");
  expect(within(card()).getByRole("button", { name: "Open artifact plan" })).toBeTruthy();
});

test("a gate's note carries its documents as one row of chips by their titles, else their short names, with no size", () => {
  const attached = (name: string, title: string) => ({
    artifact: name,
    record: `${name}-r`,
    full_name: `ship/x/${name}`,
    name,
    scope: "ship/x",
    title,
    media_type: "text/markdown",
    size: 22,
    changed: false,
    hash: "h",
  });
  const attachments = [attached("review", ""), attached("plan", "The plan")] as GateInfo["attachments"];
  show({ questions: [], gates: [gate(1, "ship/x", "2026-10-03T12:00:06.000Z", { attachments, reads: ["ship/x/plan"] })] });
  const rows = context().querySelectorAll(".chips");
  expect(rows.length).toBe(1);
  const chips = within(rows[0] as HTMLElement).getAllByRole("button");
  expect(chips.map((one) => [one.textContent, one.getAttribute("aria-label"), one.hasAttribute("title")])).toEqual([
    ["review", "Open artifact ship/x/review", false],
    ["The plan", "Open artifact ship/x/plan", false],
  ]);
  expect(context().textContent).not.toContain("It reads");
  expect(context().querySelector(".chip-size")).toBeNull();
  expect(context().querySelector(".gate-note")?.textContent).toBe("design ready");
});

test("a gate's tab names its run; its tooltip the step and who wrote the report, on a hover and on the focus", async () => {
  vi.useFakeTimers();
  try {
    show({
      questions: [],
      gates: [
        gate(1, "ship/x", "2026-10-03T12:00:06.000Z", { state: "check", note_by: "reviewer" }),
        gate(2, "polish/look", "2026-10-03T12:00:07.000Z", { state: "review" }),
      ],
    });
    const lines = () => [...screen.getByRole("tooltip").querySelectorAll(".tooltip-line")].map((one) => one.textContent);
    fireEvent.mouseEnter(tab("ship/x 1"));
    act(() => void vi.advanceTimersByTime(TOOLTIP_DELAY_MS));
    expect(lines()).toEqual(["step check", "report by reviewer"]);
    fireEvent.mouseLeave(tab("ship/x 1"));
    fireEvent.focus(tab("polish/look 1"));
    expect(lines()).toEqual(["step review"]); // no note, no author
  } finally {
    vi.useRealTimers();
  }
});

test("a refusal shows on the tab with the core's reason; the picks stay; a question closed meanwhile drops its pick", async () => {
  answer = { status: 400, body: { detail: "question #6 is answered" } };
  const questions = [question(5, "supervisor"), question(6, "supervisor")];
  const view = show({ questions });
  const [one, two] = within(card()).getAllByRole("listitem");
  fireEvent.click(within(one).getByRole("button", { name: "short" }));
  fireEvent.click(within(two).getByRole("button", { name: "long" }));
  fireEvent.click(send());
  expect((await within(card()).findByRole("alert")).textContent).toBe("question #6 is answered");
  expect(within(one).getByRole("button", { name: "short" }).getAttribute("aria-pressed")).toBe("true");
  view.rerender(<Card questions={[questions[0]]} />);
  expect(within(card()).getByRole("button", { name: "short" }).getAttribute("aria-pressed")).toBe("true");
  expect(send().disabled).toBe(false);
});

test("a gate's tab is its panel: question, note, comment, its buttons in the Send row, answered at once", async () => {
  show({ questions: [], gates: [gate(1, "task/lad-27", "2026-10-03T12:00:06.000Z", { problem: "no flow" })] });
  const panel = within(card()).getByRole("tabpanel");
  expect(within(panel).getByText("Approve the design?")).toBeTruthy();
  expect(within(panel).getByText("design ready")).toBeTruthy();
  expect(within(panel).getByText("Artifacts it reads cannot be shown: no flow")).toBeTruthy();
  const row = panel.querySelector(".waiting-send") as HTMLElement;
  expect(within(row).getAllByRole("button").map((one) => one.textContent)).toEqual(["Approve", "Reject"]);
  fireEvent.change(within(panel).getByRole("textbox", { name: "Comment for the next step (optional)" }), { target: { value: "fine" } });
  fireEvent.click(within(row).getByRole("button", { name: "Approve" }));
  await waitFor(() => expect(posted).toEqual([{ path: "/api/sessions/s/gates/1/answer", body: { option: "approve", comment: "fine" } }]));
});

test("an expanded card folds on a quote of its session, not of another", async () => {
  show({ questions: [question(5, "w1")], chat: IN_CHAT });
  fireEvent.click(within(card()).getByRole("button", { name: "Expand the card" }));
  await waitFor(() => expect(isExpanded()).toBe(true));
  act(() => sendQuote("other", "> A", () => {}));
  expect(isExpanded()).toBe(true);
  act(() => sendQuote("s", "> A", () => {}));
  await waitFor(() => expect(isExpanded()).toBe(false));
  takePending("s");
  takePending("other");
});

test("a gate's comment and an own answer stay through a switch of tabs and through expanding and folding the card", async () => {
  show({ questions: [question(5, "w1")], gates: [gate(1, "task/lad-27", "2026-10-03T12:00:06.000Z")], chat: IN_CHAT });
  const comment = () => within(card()).getByRole("textbox", { name: "Comment for the next step (optional)" }) as HTMLTextAreaElement;
  const own = () => within(card()).getByRole("textbox", { name: "Your own answer" }) as HTMLTextAreaElement;
  fireEvent.click(within(card()).getByRole("button", { name: "Other…" }));
  fireEvent.change(own(), { target: { value: "after the tag" } });
  fireEvent.click(tab("task/lad-27 1"));
  fireEvent.change(comment(), { target: { value: "check the migration" } });
  fireEvent.click(tab("w1 1"));
  expect(own().value).toBe("after the tag");
  fireEvent.click(tab("task/lad-27 1"));
  expect(comment().value).toBe("check the migration");
  fireEvent.click(within(card()).getByRole("button", { name: "Expand the card" }));
  await waitFor(() => expect(isExpanded()).toBe(true));
  expect(comment().value).toBe("check the migration");
  fireEvent.click(within(card()).getByRole("button", { name: "Collapse the card" }));
  await waitFor(() => expect(isExpanded()).toBe(false));
  expect(comment().value).toBe("check the migration");
  fireEvent.click(tab("w1 1"));
  expect(own().value).toBe("after the tag");
  fireEvent.click(tab("task/lad-27 1"));
  fireEvent.click(within(card()).getByRole("button", { name: "Approve" }));
  await waitFor(() =>
    expect(posted).toEqual([{ path: "/api/sessions/s/gates/1/answer", body: { option: "approve", comment: "check the migration" } }]),
  );
});

test("in a stopped session the gate's buttons are off and say why", () => {
  show({ questions: [], gates: [gate(1, "task/lad-27", "2026-10-03T12:00:06.000Z")], stopped: true });
  const panel = within(card()).getByRole("tabpanel");
  expect((within(panel).getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
  expect(within(panel).getByText("The session is stopped: resume it to answer.")).toBeTruthy();
});

test("focus shows the item's tab and marks the item for a moment", async () => {
  vi.useFakeTimers();
  try {
    const questions = [question(5, "supervisor"), question(6, "developer")];
    const view = show({ questions });
    view.rerender(<Card questions={questions} focus={{ key: "agent:developer", item: 6, at: 1 }} />);
    expect(selected()).toEqual([tab("developer 1")]);
    expect(card().querySelector('[data-item="6"]')?.className).toContain("marked");
    act(() => vi.advanceTimersByTime(1600));
    expect(card().querySelector('[data-item="6"]')?.className).not.toContain("marked");
  } finally {
    vi.useRealTimers();
  }
});

test("expanded in its place and back: the expand icon, then Esc or the fold icon; the focus returns", async () => {
  const { container } = show({ questions: [question(5, "w1")], chat: IN_CHAT });
  const expand = within(card()).getByRole("button", { name: "Expand the card" });
  expect(expand.getAttribute("aria-expanded")).toBe("false");
  // Esc while it is not expanded does nothing to it.
  fireEvent.keyDown(document, { key: "Escape" });
  expect(isExpanded()).toBe(false);
  fireEvent.click(expand);
  await waitFor(() => expect(isExpanded()).toBe(true));
  // In its page, where it was: no portal, no overlay, no modal dialog.
  expect(container.contains(card())).toBe(true);
  expect(document.querySelector(".waiting-overlay")).toBeNull();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(card().getAttribute("aria-modal")).toBeNull();
  const collapse = within(card()).getByRole("button", { name: "Collapse the card" });
  expect(collapse.getAttribute("aria-expanded")).toBe("true");
  expect(document.activeElement).toBe(within(card()).getByRole("tab", { name: "w1 1" }));
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(isExpanded()).toBe(false));
  expect(document.activeElement).toBe(within(card()).getByRole("button", { name: "Expand the card" }));
  fireEvent.click(within(card()).getByRole("button", { name: "Expand the card" }));
  await waitFor(() => expect(isExpanded()).toBe(true));
  fireEvent.click(within(card()).getByRole("button", { name: "Collapse the card" }));
  await waitFor(() => expect(isExpanded()).toBe(false));
  expect(document.activeElement).toBe(within(card()).getByRole("button", { name: "Expand the card" }));
});

test("while an artifact panel is open (?view= in the address), Esc leaves the expanded card to the panel", async () => {
  show({ questions: [question(5, "w1")], at: "/sessions/s/activity?view=r1", chat: IN_CHAT });
  fireEvent.click(within(card()).getByRole("button", { name: "Expand the card" }));
  await waitFor(() => expect(isExpanded()).toBe(true));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(isExpanded()).toBe(true);
});

test("the expanded card folds itself when nothing waits any more", async () => {
  const view = show({ questions: [question(5, "w1")], chat: IN_CHAT });
  fireEvent.click(within(card()).getByRole("button", { name: "Expand the card" }));
  await waitFor(() => expect(isExpanded()).toBe(true));
  view.rerender(<Card questions={[]} chat={IN_CHAT} />);
  expect(screen.queryByRole("region", { name: "What waits for you in s" })).toBeNull();
  view.rerender(<Card questions={[question(6, "w1")]} chat={IN_CHAT} />);
  expect(isExpanded()).toBe(false);
});

// Minimized and resized: only in a session's chat (`chat`).
const GATE_812 = gate(812, "task/lad-52", "2026-10-03T12:00:01.000Z", {
  question: "Archive the change and merge the pull request?",
});
const iconButton = (name: string) => within(card()).getByRole("button", { name });
const line = () => card().querySelector<HTMLButtonElement>(".waiting-line");
const isMinimized = () => card().classList.contains("minimized");
const edge = () => within(card()).queryByRole("separator", { name: "Resize the card" });

test("in a session's chat the card minimizes to its tabs and one line; the icon, the line or a tab restores it", async () => {
  const questions = [question(5, "supervisor", { summary: "Merge now?" })];
  show({ questions, gates: [GATE_812], chat: IN_CHAT });
  // The pair of icons: Minimize left of Expand.
  const icons = within(card().querySelector(".waiting-actions") as HTMLElement).getAllByRole("button");
  expect(icons.map((one) => one.getAttribute("aria-label"))).toEqual(["Minimize the card", "Expand the card"]);
  fireEvent.click(tab("task/lad-52 1"));
  fireEvent.click(iconButton("Minimize the card"));
  expect(isMinimized()).toBe(true);
  // Its tabs, none shown, and the shown tab's question on one line; no panel, no buttons.
  expect(within(card()).getAllByRole("tab")).toEqual([tab("task/lad-52 1"), tab("supervisor 1")]);
  expect(selected()).toEqual([]);
  expect(line()?.textContent).toBe("Archive the change and merge the pull request?");
  expect(within(card()).queryByRole("tabpanel")).toBeNull();
  expect(within(card()).queryByRole("button", { name: "Approve" })).toBeNull();
  expect(within(card()).queryByRole("textbox")).toBeNull();
  expect(edge()).toBeNull();
  const restore = iconButton("Restore the card");
  expect(restore.getAttribute("aria-expanded")).toBe("false");
  expect(document.activeElement).toBe(restore);
  // The icon restores, the focus on Minimize.
  fireEvent.click(restore);
  expect(isMinimized()).toBe(false);
  expect(selected()).toEqual([tab("task/lad-52 1")]);
  expect(iconButton("Minimize the card").getAttribute("aria-expanded")).toBe("true");
  expect(document.activeElement).toBe(iconButton("Minimize the card"));
  // The line restores, the focus on Minimize.
  fireEvent.click(iconButton("Minimize the card"));
  fireEvent.click(line()!);
  expect(isMinimized()).toBe(false);
  expect(within(card()).getByRole("button", { name: "Approve" })).toBeTruthy();
  expect(document.activeElement).toBe(iconButton("Minimize the card"));
  // A tab restores and shows itself.
  fireEvent.click(iconButton("Minimize the card"));
  fireEvent.click(tab("supervisor 1"));
  expect(isMinimized()).toBe(false);
  expect(selected()).toEqual([tab("supervisor 1")]);
});

test("a choice gate's pick stays across the tabs and the minimized card, as its comment does", () => {
  const choosing = { ...GATE_812, kind: "choice" as const, options: ["ship", "rework"], recommendation: given("ship") };
  show({ questions: [question(5, "supervisor")], gates: [choosing], chat: IN_CHAT });
  fireEvent.click(tab("task/lad-52 1"));
  const pressed = () =>
    within(within(card()).getByRole("group", { name: "Choices" }))
      .getAllByRole("button")
      .filter((one) => one.getAttribute("aria-pressed") === "true")
      .map((one) => one.textContent);
  expect(pressed()).toEqual(["✓ ship"]);
  fireEvent.click(within(card()).getByRole("button", { name: "rework" }));
  fireEvent.click(tab("supervisor 1"));
  fireEvent.click(tab("task/lad-52 1"));
  expect(pressed()).toEqual(["rework"]);
  fireEvent.click(iconButton("Minimize the card"));
  fireEvent.click(iconButton("Restore the card"));
  expect(pressed()).toEqual(["rework"]);
  fireEvent.click(within(card()).getByRole("button", { name: "rework" })); // unpicked: none, not the recommended one
  fireEvent.click(tab("supervisor 1"));
  fireEvent.click(tab("task/lad-52 1"));
  expect(pressed()).toEqual([]);
});

test("a minimized agent's tab shows its first question on the line", () => {
  show({ questions: [question(5, "w1", { summary: "First?" }), question(6, "w1", { summary: "Second?" })], chat: IN_CHAT });
  fireEvent.click(iconButton("Minimize the card"));
  expect(line()?.textContent).toBe("First?");
});

test("a new tab restores a minimized card, the shown tab kept; a question added to a tab does not", () => {
  const view = show({ questions: [question(5, "supervisor")], gates: [GATE_812], chat: IN_CHAT });
  fireEvent.click(tab("task/lad-52 1"));
  fireEvent.click(iconButton("Minimize the card"));
  // One more question in the supervisor's tab: still minimized, the tab's count says so.
  const more = [question(5, "supervisor"), question(6, "supervisor")];
  view.rerender(<Card questions={more} gates={[GATE_812]} chat={IN_CHAT} />);
  expect(isMinimized()).toBe(true);
  expect(tab("supervisor 2")).toBeTruthy();
  // A gate of another run: restored, with the tab the human chose.
  const other = gate(813, "task/lad-53", "2026-10-03T12:00:09.000Z");
  view.rerender(<Card questions={more} gates={[GATE_812, other]} chat={IN_CHAT} />);
  expect(isMinimized()).toBe(false);
  expect(within(card()).getAllByRole("tab")).toHaveLength(3);
  expect(selected()).toEqual([tab("task/lad-52 1")]);
  expect(localStorage.getItem("lado.waitingMinimized.s")).toBeNull(); // forgotten
  // An agent with no tab before asks: restored too.
  fireEvent.click(iconButton("Minimize the card"));
  view.rerender(<Card questions={[...more, question(7, "developer")]} gates={[GATE_812, other]} chat={IN_CHAT} />);
  expect(isMinimized()).toBe(false);
});

test("an agent whose tab went away asks again: a new tab, so a minimized card restores itself", () => {
  const view = show({ questions: [question(5, "supervisor")], gates: [GATE_812], chat: IN_CHAT });
  fireEvent.click(iconButton("Minimize the card"));
  view.rerender(<Card questions={[]} gates={[GATE_812]} chat={IN_CHAT} />); // answered elsewhere
  expect(isMinimized()).toBe(true);
  expect(JSON.parse(localStorage.getItem("lado.waitingMinimized.s") ?? "null")).toEqual(["gate:812"]);
  view.rerender(<Card questions={[question(9, "supervisor")]} gates={[GATE_812]} chat={IN_CHAT} />);
  expect(isMinimized()).toBe(false);
});

test("when nothing waits any more the minimized card is forgotten, so the next question shows whole", () => {
  const view = show({ questions: [question(5, "supervisor")], chat: IN_CHAT });
  fireEvent.click(iconButton("Minimize the card"));
  view.rerender(<Card questions={[]} chat={IN_CHAT} />);
  expect(localStorage.getItem("lado.waitingMinimized.s")).toBeNull();
  view.rerender(<Card questions={[question(9, "supervisor")]} chat={IN_CHAT} />);
  expect(isMinimized()).toBe(false);
});

test("what waits not loaded yet forgets nothing of a minimized card", () => {
  localStorage.setItem("lado.waitingMinimized.s", JSON.stringify(["gate:812", "agent:supervisor"]));
  const loading = { feed: null, loaded: false };
  // The questions came, the gates not yet: then both.
  const view = show({ questions: [question(5, "supervisor")], gates: [], chat: loading });
  expect(isMinimized()).toBe(true);
  view.rerender(<Card questions={[question(5, "supervisor")]} gates={[GATE_812]} chat={IN_CHAT} />);
  expect(isMinimized()).toBe(true);
  expect(JSON.parse(localStorage.getItem("lado.waitingMinimized.s") ?? "null")).toEqual(["gate:812", "agent:supervisor"]);
  // Nothing loaded: nothing forgotten either.
  view.rerender(<Card questions={[]} gates={[]} chat={loading} />);
  expect(localStorage.getItem("lado.waitingMinimized.s")).not.toBeNull();
});

test("a minimized card stays minimized when it is drawn again (a reload), while its tabs are the same or fewer", () => {
  const view = show({ questions: [question(5, "supervisor")], gates: [GATE_812], chat: IN_CHAT });
  fireEvent.click(iconButton("Minimize the card"));
  const stored = JSON.parse(localStorage.getItem("lado.waitingMinimized.s") ?? "null");
  expect(stored).toEqual(["gate:812", "agent:supervisor"]);
  view.unmount();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT }); // the question was answered elsewhere
  expect(isMinimized()).toBe(true);
  fireEvent.click(iconButton("Restore the card"));
  expect(localStorage.getItem("lado.waitingMinimized.s")).toBeNull();
});

test("a minimized card expands whole; folding it brings it back minimized", async () => {
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT });
  fireEvent.click(iconButton("Minimize the card"));
  fireEvent.click(iconButton("Expand the card"));
  await waitFor(() => expect(isExpanded()).toBe(true));
  expect(isMinimized()).toBe(false);
  expect(within(card()).getByRole("button", { name: "Approve" })).toBeTruthy();
  expect(within(card()).queryByRole("button", { name: /^(Minimize|Restore) the card$/ })).toBeNull();
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(isExpanded()).toBe(false));
  expect(isMinimized()).toBe(true);
  expect(document.activeElement).toBe(iconButton("Expand the card"));
});

test("on Needs you (no chat) the card has no minimize or expand icon and no edge, whatever its chat keeps", () => {
  localStorage.setItem("lado.waitingMinimized.s", JSON.stringify(["gate:812"]));
  localStorage.setItem("lado.waitingHeight", "230");
  show({ questions: [], gates: [GATE_812] });
  expect(isMinimized()).toBe(false);
  expect(within(card()).queryByRole("button", { name: /^(Minimize|Restore|Expand) the card$/ })).toBeNull();
  expect(edge()).toBeNull();
  expect(card().style.getPropertyValue("--waiting-height")).toBe("");
});

test("in the chat an edge above the card sets its height in its bounds, kept for every session; a double click forgets it", () => {
  columnWidth(null);
  show({ questions: [], gates: [GATE_812], chat: { feed: 400, loaded: true } });
  FakeResizeObserver.resize(
    () => 800,
    () => 300, // the card, laid out by the stylesheet
  );
  const separator = edge()!;
  expect(separator.getAttribute("aria-orientation")).toBe("horizontal");
  // As laid out until the human moves it: the card and the feed share 700 px, the feed keeps 160.
  expect([separator.getAttribute("aria-valuenow"), separator.getAttribute("aria-valuemax")]).toEqual(["300", "540"]);
  expect(card().style.getPropertyValue("--waiting-height")).toBe("");
  fireEvent.keyDown(separator, { key: "ArrowDown" });
  expect(card().style.getPropertyValue("--waiting-height")).toBe("260px");
  expect(localStorage.getItem("lado.waitingHeight")).toBe("260");
  fireEvent.pointerDown(separator, { clientY: 500, pointerId: 1 });
  fireEvent.pointerMove(separator, { clientY: 100 });
  expect(card().style.getPropertyValue("--waiting-height")).toBe("540px"); // no higher
  fireEvent.pointerUp(separator);
  fireEvent.doubleClick(separator);
  expect(card().style.getPropertyValue("--waiting-height")).toBe("");
  expect(localStorage.getItem("lado.waitingHeight")).toBeNull();
});

test("dragged below the least height the card minimizes when the edge is let go, not before; the keys at once", () => {
  columnWidth(null);
  const view = show({ questions: [], gates: [GATE_812], chat: { feed: 400, loaded: true } });
  FakeResizeObserver.resize(
    () => 800,
    () => 300,
  );
  let separator = edge()!;
  fireEvent.pointerDown(separator, { clientY: 100, pointerId: 1 });
  fireEvent.pointerMove(separator, { clientY: 400 }); // 0: below its least height
  expect(isMinimized()).toBe(false);
  expect(card().style.getPropertyValue("--waiting-height")).toBe(`${WAITING_MIN}px`);
  fireEvent.pointerMove(separator, { clientY: 150 }); // back up before the release
  fireEvent.pointerUp(separator);
  expect(isMinimized()).toBe(false);
  expect(card().style.getPropertyValue("--waiting-height")).toBe("250px");
  fireEvent.pointerDown(separator, { clientY: 100, pointerId: 1 });
  fireEvent.pointerMove(separator, { clientY: 400 });
  fireEvent.pointerUp(separator);
  expect(isMinimized()).toBe(true);
  expect(document.activeElement).toBe(iconButton("Restore the card"));
  // The keys: below the least height minimizes at once.
  fireEvent.click(iconButton("Restore the card"));
  view.rerender(<Card questions={[]} gates={[GATE_812]} chat={{ feed: 400, loaded: true }} />);
  separator = edge()!;
  for (let i = 0; i < 3 && !isMinimized(); i++) fireEvent.keyDown(edge()!, { key: "ArrowDown" });
  expect(isMinimized()).toBe(true);
});

test("a stored height too tall for the chat shows lower and is kept; dragged below the least height the card minimizes", () => {
  localStorage.setItem("lado.waitingHeight", "600");
  columnWidth(null);
  show({ questions: [], gates: [GATE_812], chat: { feed: 160, loaded: true } });
  FakeResizeObserver.resize(
    () => 800,
    () => 400,
  );
  expect(card().style.getPropertyValue("--waiting-height")).toBe("400px"); // 160 + 400 - 160
  expect(localStorage.getItem("lado.waitingHeight")).toBe("600");
  const separator = edge()!;
  fireEvent.pointerDown(separator, { clientY: 100, pointerId: 1 });
  fireEvent.pointerMove(separator, { clientY: 100 + 400 - WAITING_MIN });
  expect(isMinimized()).toBe(false);
  expect(card().style.getPropertyValue("--waiting-height")).toBe(`${WAITING_MIN}px`);
  fireEvent.pointerMove(separator, { clientY: 100 + 400 - WAITING_MIN + 1 });
  expect(isMinimized()).toBe(false); // until the edge is let go
  fireEvent.pointerUp(separator);
  expect(isMinimized()).toBe(true);
  expect(localStorage.getItem("lado.waitingHeight")).toBe(String(WAITING_MIN)); // kept for the restore
  expect(document.activeElement).toBe(iconButton("Restore the card"));
});

// The human's files in the card's fields (docs/design/ui.md, The waiting card: Fields).

const file = (name: string, bytes = 10, type = "") => new File(["x".repeat(bytes)], name, { type });
const questionItem = (id: number) => (card().querySelector(`li[data-item="${id}"]`) ?? within(card()).getByRole("tabpanel")) as HTMLElement;
const chipsIn = (where: HTMLElement) => Array.from(where.querySelectorAll(".file-chip .file-name")).map((one) => one.textContent);

async function attach(where: HTMLElement, ...files: File[]) {
  const clip = within(where).getByRole("button", { name: "Attach files" });
  await waitFor(() => expect(clip.getAttribute("title")).toContain("up to 2 files")); // the limits are loaded
  fireEvent.change(clip.parentElement!.querySelector("input[type=file]")!, { target: { files } });
}

test("Other… of files only is an answer: Send uploads them, then answers with their names; a choice takes no files", async () => {
  show({ questions: [question(5, "w1"), question(6, "w1")] });
  const [one, two] = [questionItem(5), questionItem(6)];
  fireEvent.click(within(one).getByRole("button", { name: "short" }));
  expect(within(one).queryByRole("button", { name: "Attach files" })).toBeNull();
  fireEvent.click(within(two).getByRole("button", { name: "Other…" }));
  expect(send().disabled).toBe(true);
  await attach(two, file("shot.png", 10, "image/png"));
  expect(chipsIn(two)).toEqual(["shot.png"]);
  expect(send().disabled).toBe(false);
  fireEvent.click(send());
  await waitFor(() =>
    expect(posted).toEqual([
      {
        path: "/api/sessions/s/answers",
        body: {
          answers: [
            { question: 5, choice: "short", skip: false },
            { question: 6, text: "", skip: false, artifacts: ["shot-1a2b3c4d.png"] },
          ],
        },
      },
    ]),
  );
  expect(uploads).toEqual(["shot.png"]);
});

test("the card loads the limits: a file attached as soon as Other… shows has its type and thumbnail", async () => {
  show({ questions: [question(5, "w1")] });
  await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([path]) => path === "/api/limits")).toBe(true));
  await act(async () => {}); // the limits are in
  fireEvent.click(within(questionItem(5)).getByRole("button", { name: "Other…" }));
  const input = questionItem(5).querySelector("input[type=file]")!;
  fireEvent.change(input, { target: { files: [file("shot.png", 10, "image/png")] } });
  expect(questionItem(5).querySelector(".file-chip img")?.getAttribute("src")).toBe("blob:thumb-1");
  expect(questionItem(5).querySelector(".file-unseen")).toBeNull();
});

test("the files stay with their question from Other… to Skip and through a switch of tabs; a question closed elsewhere drops them", async () => {
  const gates = [gate(1, "task/lad-27", "2026-10-03T12:00:30.000Z")];
  const view = show({ questions: [question(5, "w1")], gates });
  fireEvent.click(within(questionItem(5)).getByRole("button", { name: "Other…" }));
  await attach(questionItem(5), file("shot.png", 10, "image/png"));
  fireEvent.click(within(questionItem(5)).getByRole("button", { name: "Skip" }));
  expect(chipsIn(questionItem(5))).toEqual(["shot.png"]);
  fireEvent.click(tab("task/lad-27 1"));
  fireEvent.click(tab("w1 1"));
  expect(chipsIn(questionItem(5))).toEqual(["shot.png"]);
  fireEvent.click(send());
  await waitFor(() =>
    expect(posted.at(-1)?.body).toEqual({ answers: [{ question: 5, skip: true, artifacts: ["shot-1a2b3c4d.png"] }] }),
  );
  expect(revoked).toEqual([]);
  view.rerender(<Card questions={[question(7, "w1")]} gates={gates} />);
  await waitFor(() => expect(revoked).toEqual(["blob:thumb-1"]));
  fireEvent.click(within(questionItem(7)).getByRole("button", { name: "Other…" }));
  expect(chipsIn(questionItem(7))).toEqual([]);
});

test("a file dropped on a field goes to it; dropped elsewhere on the card it goes nowhere, and the browser does not open it", async () => {
  show({ questions: [question(5, "w1")] });
  fireEvent.click(within(questionItem(5)).getByRole("button", { name: "Other…" }));
  await attach(questionItem(5)); // the limits are loaded
  const box = questionItem(5).querySelector(".composer-box") as HTMLElement;
  const dragged = { types: ["Files"], files: [file("server.log")] };
  expect(fireEvent.dragOver(box, { dataTransfer: dragged })).toBe(false);
  expect(box.classList.contains("dropping")).toBe(true);
  expect(within(box).getByText("Drop to attach · up to 2 files, 1000 B each")).toBeTruthy();
  fireEvent.drop(box, { dataTransfer: dragged });
  expect(chipsIn(questionItem(5))).toEqual(["server.log"]);
  const text = within(questionItem(5)).getByText("Question 5?");
  expect(fireEvent.dragOver(text, { dataTransfer: dragged })).toBe(false);
  expect(fireEvent.drop(text, { dataTransfer: { types: ["Files"], files: [file("other.log")] } })).toBe(false);
  expect(chipsIn(questionItem(5))).toEqual(["server.log"]);
});

test("a gate's comment takes files: their count beside its buttons; a button uploads them, then answers with their names", async () => {
  show({ questions: [], gates: [gate(1, "task/lad-27", "2026-10-03T12:00:06.000Z")] });
  const panel = within(card()).getByRole("tabpanel");
  await attach(panel, file("shot.png", 100, "image/png"), file("server.log", 96));
  const row = panel.querySelector(".waiting-send") as HTMLElement;
  expect(within(row).getByText("2 files, 196 B")).toBeTruthy();
  fireEvent.change(within(panel).getByRole("textbox", { name: "Comment for the next step (optional)" }), { target: { value: "see the log" } });
  fireEvent.click(within(row).getByRole("button", { name: "Reject" }));
  await waitFor(() =>
    expect(posted).toEqual([
      {
        path: "/api/sessions/s/gates/1/answer",
        body: { option: "reject", comment: "see the log", artifacts: ["shot-1a2b3c4d.png", "server-1a2b3c4d.log"] },
      },
    ]),
  );
});

test("a failed upload leaves the gate open: its chip red with the reason; the next try uploads only that file", async () => {
  refusedUploads = { "server.log": "disk full" };
  show({ questions: [], gates: [gate(1, "task/lad-27", "2026-10-03T12:00:06.000Z")] });
  const panel = within(card()).getByRole("tabpanel");
  await attach(panel, file("shot.png", 10, "image/png"), file("server.log"));
  fireEvent.click(within(panel).getByRole("button", { name: "Approve" }));
  await waitFor(() =>
    expect(within(panel).getByRole("alert").textContent).toBe(
      "server.log was not uploaded: disk full. Remove it, or answer again to try it again.",
    ),
  );
  expect(posted).toEqual([]);
  expect(panel.querySelector(".file-chip.failed .file-size")?.textContent).toBe("disk full");
  refusedUploads = {};
  fireEvent.click(within(panel).getByRole("button", { name: "Approve" }));
  await waitFor(() => expect(posted).toHaveLength(1));
  expect(uploads).toEqual(["shot.png", "server.log", "server.log"]);
});

// On a phone (docs/design/ui.md, Phone layout)

test("on a phone held sideways the card starts minimized, a tab shows it expanded, Esc minimizes it again", async () => {
  FakeScreen.sideways();
  show({ questions: [question(5, "supervisor")], gates: [GATE_812], chat: IN_CHAT });
  expect(isMinimized()).toBe(true);
  expect(line()?.textContent).toBe("Archive the change and merge the pull request?");
  expect(within(card()).queryByRole("button", { name: /^(Minimize|Restore) the card$/ })).toBeNull();
  fireEvent.click(tab("supervisor 1"));
  await waitFor(() => expect(isExpanded()).toBe(true));
  expect(selected()).toEqual([tab("supervisor 1")]);
  expect(within(card()).getByRole("button", { name: /^Send / })).toBeTruthy();
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(isExpanded()).toBe(false));
  expect(isMinimized()).toBe(true);
  fireEvent.click(line()!); // the line shows it too
  await waitFor(() => expect(isExpanded()).toBe(true));
  fireEvent.click(iconButton("Collapse the card"));
  await waitFor(() => expect(isMinimized()).toBe(true));
  expect(localStorage.getItem("lado.waitingMinimized.s")).toBeNull(); // the layout's fold, not the human's
});

test("turned upright, a card minimized only by the phone held sideways shows whole", () => {
  const phone = FakeScreen.sideways();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT });
  expect(isMinimized()).toBe(true);
  phone.set({ width: 390, height: 844 });
  expect(isMinimized()).toBe(false);
  expect(within(card()).getByRole("button", { name: "Approve" })).toBeTruthy();
});

test("turned upright from an expanded card, the card folds back in its place", async () => {
  const phone = FakeScreen.sideways();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT });
  fireEvent.click(tab("task/lad-52 1"));
  await waitFor(() => expect(isExpanded()).toBe(true));
  phone.set({ width: 390, height: 844 });
  expect(isExpanded()).toBe(false);
  expect(isMinimized()).toBe(false);
});

test("the human's own minimized card stays minimized on a phone, and is still theirs upright", () => {
  localStorage.setItem("lado.waitingMinimized.s", JSON.stringify(["gate:812"]));
  const phone = FakeScreen.sideways();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT });
  expect(isMinimized()).toBe(true);
  phone.set({ width: 390, height: 844 });
  expect(isMinimized()).toBe(true);
  expect(localStorage.getItem("lado.waitingMinimized.s")).toBe(JSON.stringify(["gate:812"]));
});

test("on a phone the card has no edge and keeps no height of its own", () => {
  localStorage.setItem("lado.waitingHeight", "230");
  FakeScreen.phone();
  show({ questions: [], gates: [GATE_812], chat: { feed: 400, loaded: true } });
  expect(edge()).toBeNull();
  expect(card().classList.contains("sized")).toBe(false);
  expect(within(card()).getByRole("button", { name: "Minimize the card" })).toBeTruthy(); // upright: as on a computer
});

test("upright on a phone the human's own minimize is remembered, as on a computer", () => {
  FakeScreen.phone();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT });
  fireEvent.click(iconButton("Minimize the card"));
  expect(isMinimized()).toBe(true);
  expect(localStorage.getItem("lado.waitingMinimized.s")).toBe(JSON.stringify(["gate:812"]));
});

// LAD-126: with the keyboard open the chat has no room for the card above the composer.
const commentField = () => within(card()).getByRole("textbox", { name: "Comment for the next step (optional)" });

test("on a phone in the chat a field in focus keeps the card unexpanded and marks it typing, until the focus leaves", () => {
  FakeScreen.phone();
  const fold = vi.fn();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT, onFold: fold });
  act(() => commentField().focus());
  expect(isExpanded()).toBe(false);
  expect(card().classList.contains("typing")).toBe(true);
  expect(fold).toHaveBeenLastCalledWith({ line: "Commenting on gate #812 above" });
  act(() => commentField().blur());
  expect(card().classList.contains("typing")).toBe(false);
  expect(fold).toHaveBeenLastCalledWith(null);
});

test("on a phone a button pressed keeps the focus in the field, so nothing moves under the finger", () => {
  FakeScreen.phone();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT });
  act(() => commentField().focus());
  const approve = within(card()).getByRole("button", { name: "Approve" });
  expect(fireEvent.mouseDown(approve)).toBe(false); // its default, the focus, prevented
  expect(fireEvent.mouseDown(commentField())).toBe(true);
});

test("on a phone Other… keeps the card unexpanded, the own answer focused", () => {
  FakeScreen.phone();
  const fold = vi.fn();
  show({ questions: [question(5, "supervisor")], chat: IN_CHAT, onFold: fold });
  fireEvent.click(within(card()).getByRole("button", { name: "Other…" }));
  expect(isExpanded()).toBe(false);
  expect(document.activeElement).toBe(within(card()).getByRole("textbox", { name: "Your own answer" }));
  expect(card().classList.contains("typing")).toBe(true);
  expect(fold.mock.lastCall?.[0].line).toBe("Answering question #5 above · ");
});

test("on a phone the expanded card keeps its context with a field in focus", () => {
  FakeScreen.phone();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT });
  fireEvent.click(iconButton("Expand the card"));
  act(() => commentField().focus());
  expect([isExpanded(), card().classList.contains("typing")]).toEqual([true, false]);
});

test("on a phone a field in the context comes back into view when the card is laid out anew", () => {
  FakeScreen.phone();
  columnWidth(null);
  const scrolled: Element[] = [];
  Element.prototype.scrollIntoView = function (this: Element) {
    scrolled.push(this);
  };
  try {
    show({ questions: [question(5, "w1"), question(6, "w1")], chat: IN_CHAT });
    fireEvent.click(within(card()).getAllByRole("button", { name: "Other…" })[0]);
    scrolled.length = 0;
    FakeResizeObserver.resize(
      () => 400,
      () => 300,
    );
    expect(scrolled).toEqual([card().querySelector(".answer-box")]);
  } finally {
    delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
  }
});

test("a field's focus changes nothing on a computer, nor on Needs you on a phone", () => {
  new FakeScreen("fine", 700, 844);
  const fold = vi.fn();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT, onFold: fold });
  act(() => commentField().focus());
  expect([isExpanded(), card().classList.contains("typing")]).toEqual([false, false]);
  expect(fold).not.toHaveBeenCalledWith(expect.objectContaining({ line: expect.anything() }));
  cleanup();
  FakeScreen.phone();
  show({ questions: [], gates: [GATE_812] });
  act(() => commentField().focus());
  expect([isExpanded(), card().classList.contains("typing")]).toEqual([false, false]);
});

test("on a phone the expand button still puts the focus on the shown tab", async () => {
  FakeScreen.phone();
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT });
  fireEvent.click(iconButton("Expand the card"));
  await waitFor(() => expect(isExpanded()).toBe(true));
  expect(document.activeElement).toBe(tab("task/lad-52 1"));
});

test("Esc in a dialog over the page leaves an expanded card as it is", async () => {
  show({ questions: [], gates: [GATE_812], chat: IN_CHAT });
  fireEvent.click(iconButton("Expand the card"));
  await waitFor(() => expect(isExpanded()).toBe(true));
  const dialog = document.createElement("dialog");
  const inside = document.createElement("button");
  dialog.append(inside);
  document.body.append(dialog);
  fireEvent.keyDown(inside, { key: "Escape" });
  expect(isExpanded()).toBe(true);
  dialog.remove();
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(isExpanded()).toBe(false));
});

// The parts of a tab (docs/design/ui.md, The waiting card): the head, the report, the
// recommendation's splitter and the footer whole under them.
const head = () => card().querySelector(".waiting-head") as HTMLElement;
const foot = () => card().querySelector(".waiting-foot") as HTMLElement;
const context = () => within(card()).getByRole("region", { name: "Context of the card" });
const GATE_RECOMMENDED = gate(1, "ship/x", "2026-10-03T12:00:06.000Z", { note_body: "the long note", recommendation: given("reject") });

// jsdom lays out nothing: an element of `name`'s class as tall as `content`, showing `box`.
function laidOut(name: string, content: number, box: number) {
  const of = (element: HTMLElement, tall: number) => (element.classList.contains(name) ? tall : 0);
  const heights = vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(function (this: HTMLElement) {
    return of(this, content);
  });
  const shown = vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(function (this: HTMLElement) {
    return of(this, box);
  });
  return () => {
    heights.mockRestore();
    shown.mockRestore();
  };
}

test.each([
  ["a session's chat", IN_CHAT],
  ["Needs you", undefined],
])("in %s a gate's tab is its head, its report and its footer whole under them", (_, chat) => {
  show({ questions: [], gates: [GATE_RECOMMENDED], chat });
  const panel = within(card()).getByRole("tabpanel");
  // Only the chat has the recommendation's splitter.
  expect([...panel.children].map((one) => one.className.split(" ")[0])).toEqual(
    chat ? ["waiting-head", "waiting-scroll", "splitter", "waiting-foot"] : ["waiting-head", "waiting-scroll", "waiting-foot"],
  );
  const question = within(head()).getByRole("heading", { level: 3, name: "Approve the design?" });
  expect(head().textContent).toBe("Approve the design?"); // no run, step or gate beside it
  expect(panel.getAttribute("aria-labelledby")).toBe(question.id);
  expect(within(context()).getByText("the long note")).toBeTruthy();
  expect(context().contains(question)).toBe(false);
  const parts = [...foot().children].map((one) => one.className.split(" ")[0]);
  expect(parts).toEqual(["rec", "answer", "waiting-send"]);
  expect(foot().contains(context())).toBe(false);
});

test("the report is a stop of the Tab key in the chat; whole on Needs you it is none", () => {
  show({ questions: [], gates: [GATE_RECOMMENDED], chat: IN_CHAT });
  expect(context().getAttribute("tabindex")).toBe("0");
  cleanup();
  show({ questions: [], gates: [GATE_RECOMMENDED] });
  expect(card().classList.contains("whole")).toBe(true);
  expect(context().hasAttribute("tabindex")).toBe(false);
});

test("a gate with no note has no report, and a line parts its head from the footer only with a report", () => {
  show({ questions: [], gates: [gate(1, "ship/x", "2026-10-03T12:00:06.000Z", { note: "" })], chat: IN_CHAT });
  expect(within(card()).queryByRole("region", { name: "Context of the card" })).toBeNull();
  expect(foot().classList.contains("ruled")).toBe(false);
  cleanup();
  show({ questions: [], gates: [gate(1, "ship/x", "2026-10-03T12:00:06.000Z")], chat: IN_CHAT });
  expect(foot().classList.contains("ruled")).toBe(true); // no recommendation: no splitter, a line
});

// jsdom lays out nothing: the head's text `content` wide in a line `box` wide.
function headLaidOut(content: number, box: number) {
  const of = (element: HTMLElement, wide: number) => (element.classList.contains("waiting-head-text") ? wide : 0);
  const widths = vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(function (this: HTMLElement) {
    return of(this, content);
  });
  const shown = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (this: HTMLElement) {
    return of(this, box);
  });
  return () => {
    widths.mockRestore();
    shown.mockRestore();
  };
}

test("a head cut on its line shows the whole question in a tooltip and takes the focus; the report does not repeat it", () => {
  const restore = headLaidOut(900, 400);
  vi.useFakeTimers();
  try {
    show({ questions: [question(5, "w1", { body: "the details" })] });
    const text = head().querySelector("h3") as HTMLElement;
    expect(text.getAttribute("tabindex")).toBe("0");
    fireEvent.mouseEnter(text);
    act(() => void vi.advanceTimersByTime(TOOLTIP_DELAY_MS));
    expect(screen.getByRole("tooltip").textContent).toBe("Question 5?");
    expect(within(context()).queryByText("Question 5?")).toBeNull();
  } finally {
    vi.useRealTimers();
    restore();
  }
});

test("a head that fits has no tooltip and is no stop of the Tab key", () => {
  vi.useFakeTimers();
  try {
    show({ questions: [question(5, "w1", { body: "the details" })] });
    const text = head().querySelector("h3") as HTMLElement;
    expect(text.hasAttribute("tabindex")).toBe(false);
    fireEvent.mouseEnter(text);
    act(() => void vi.advanceTimersByTime(TOOLTIP_DELAY_MS));
    expect(screen.queryByRole("tooltip")).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

test("a report cut fades at its lower edge until its end, with no ↓ more; a whole one never fades", () => {
  const restore = laidOut("waiting-scroll", 500, 100);
  try {
    show({ questions: [], gates: [GATE_RECOMMENDED], chat: IN_CHAT });
    expect(context().classList.contains("has-more")).toBe(true);
    expect(within(card()).queryByRole("button", { name: /more/ })).toBeNull();
    context().scrollTop = 400;
    fireEvent.scroll(context());
    expect(context().classList.contains("has-more")).toBe(false);
    context().scrollTop = 100;
    fireEvent.scroll(context());
    expect(context().classList.contains("has-more")).toBe(true);
    cleanup();
    show({ questions: [], gates: [GATE_RECOMMENDED] }); // Needs you
    expect(context().classList.contains("has-more")).toBe(false);
  } finally {
    restore();
  }
});

test("a single question's choices, Other…, Skip and its field stand in the footer, Send under them", () => {
  show({ questions: [question(5, "w1", { body: "the details" })] });
  expect(within(card()).queryByRole("listitem")).toBeNull();
  const choices = within(foot()).getByRole("group", { name: "Choices" });
  expect(within(choices).getAllByRole("button").map((one) => one.textContent)).toEqual(["short", "long", "Other…", "Skip"]);
  fireEvent.click(within(choices).getByRole("button", { name: "Other…" }));
  expect(within(foot()).getByRole("textbox", { name: "Your own answer" })).toBeTruthy();
  const row = foot().querySelector(".waiting-send") as HTMLElement;
  expect(within(row).getAllByRole("button").map((one) => one.textContent)).toEqual(["Send answer to w1"]);
});

test("choices that do not fit scroll as a focusable group with a fade", () => {
  const restore = laidOut("waiting-choices", 300, 160);
  try {
    show({ questions: [question(5, "w1")] });
    const choices = within(foot()).getByRole("group", { name: "Choices" });
    expect(choices.getAttribute("tabindex")).toBe("0");
    expect((choices.parentElement as HTMLElement).classList.contains("cut")).toBe(true);
  } finally {
    restore();
  }
});

test("choices that fit are no stop of the Tab key", () => {
  show({ questions: [question(5, "w1")] });
  expect(within(foot()).getByRole("group", { name: "Choices" }).getAttribute("tabindex")).toBeNull();
});

test("a tab of several questions has no head: they stand in the report, Send and the count in the footer", () => {
  show({ questions: [question(5, "w1", { recommendation: given("short") }), question(6, "w1"), question(7, "w1")], chat: IN_CHAT });
  expect(head()).toBeNull();
  const panel = within(card()).getByRole("tabpanel");
  expect(panel.getAttribute("aria-labelledby")).toBe(tab("w1 3").id);
  const list = within(context()).getByRole("list", { name: "Questions from w1" });
  const [one] = within(list).getAllByRole("listitem");
  // Each question's recommendation is whole in the report: no splitter.
  expect(within(one).getByRole("note", { name: "Supervisor's recommendation" })).toBeTruthy();
  expect(within(card()).queryByRole("separator", { name: "Resize the recommendation" })).toBeNull();
  const group = within(one).getByRole("group", { name: "Answer to question #5" });
  expect(within(group).getAllByRole("button").map((b) => b.textContent)).toEqual(["✓ short", "long", "Other…", "Skip"]);
  expect(within(foot()).getByRole("button", { name: "Send 3 answers to w1" })).toBeTruthy();
  expect(within(foot()).getByText("1 of 3 answered")).toBeTruthy();
});

test("Skip is a pill after Other…: it opens its comment, a second click takes it back, and the comment goes with Send", async () => {
  show({ questions: [question(5, "w1")] });
  const skip = () => within(card()).getByRole("button", { name: "Skip" });
  expect(skip().className).toBe("waiting-option other");
  fireEvent.click(skip());
  expect(skip().getAttribute("aria-pressed")).toBe("true");
  expect(document.activeElement).toBe(within(foot()).getByRole("textbox", { name: "Why you skip it (optional)" }));
  fireEvent.click(skip());
  expect(skip().getAttribute("aria-pressed")).toBe("false");
  expect(within(foot()).queryByRole("textbox", { name: "Why you skip it (optional)" })).toBeNull();
  fireEvent.click(skip());
  fireEvent.change(within(foot()).getByRole("textbox", { name: "Why you skip it (optional)" }), { target: { value: "not now" } });
  fireEvent.click(send());
  await waitFor(() =>
    expect(posted).toEqual([{ path: "/api/sessions/s/answers", body: { answers: [{ question: 5, skip: true, text: "not now" }] } }]),
  );
});

test("the recommended choice is marked ✓ while it stays picked, and its name stays the choice", () => {
  show({ questions: [question(5, "w1", { recommendation: given("long") })] });
  const long = within(card()).getByRole("button", { name: "long" });
  expect(long.textContent).toBe("✓ long");
  fireEvent.click(within(card()).getByRole("button", { name: "short" }));
  expect(within(card()).getByRole("button", { name: "short" }).textContent).toBe("short");
  expect(within(card()).getByRole("button", { name: "long" }).textContent).toBe("long");
});

test("a Send off for want of an answer says why, by a hint around it", async () => {
  vi.useFakeTimers();
  try {
    show({ questions: [question(5, "w1")] });
    const hint = send().parentElement as HTMLElement;
    expect(hint.getAttribute("tabindex")).toBe("0");
    fireEvent.mouseEnter(hint);
    act(() => void vi.advanceTimersByTime(TOOLTIP_DELAY_MS));
    expect(screen.getByRole("tooltip").textContent).toContain("Choose an answer first");
    fireEvent.mouseLeave(hint);
    fireEvent.click(within(card()).getByRole("button", { name: "short" }));
    expect(send().disabled).toBe(false);
    expect((send().parentElement as HTMLElement).getAttribute("tabindex")).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

test("in a stopped session a tab of questions says why Send is off, with no hint", () => {
  show({ questions: [question(5, "w1")], stopped: true });
  expect(within(foot()).getByText("The session is stopped: resume it to answer.")).toBeTruthy();
  expect((send().parentElement as HTMLElement).getAttribute("tabindex")).toBeNull();
});

test("the height the human gives leaves room for the tabs, the head and the footer, which never give way", () => {
  columnWidth(null);
  localStorage.setItem("lado.waitingHeight", "300");
  show({ questions: [], gates: [GATE_812], chat: { feed: 400, loaded: true } });
  const sizes: Record<string, number> = { "waiting-tabs-row": 40, "waiting-head": 45, "waiting-foot": 150 };
  FakeResizeObserver.resize(
    () => 800,
    (target) => Object.entries(sizes).find(([name]) => target.classList.contains(name))?.[1] ?? 300,
  );
  expect(card().classList.contains("sized")).toBe(true);
  expect(card().style.getPropertyValue("--waiting-height")).toBe("300px");
  expect(card().style.getPropertyValue("--waiting-rest")).toBe("237px"); // the tabs, the head, the footer, the panel's borders
});

test("the chat's height sets the card's limit at half of it; with no height of its own, none", () => {
  show({ questions: [question(5, "w1")], chat: { feed: 400, height: 700, loaded: true } });
  expect(card().style.getPropertyValue("--waiting-max")).toBe("350px");
  cleanup();
  show({ questions: [question(5, "w1")], chat: { feed: 400, height: null, loaded: true } });
  expect(card().style.getPropertyValue("--waiting-max")).toBe("");
});

test("the card knows what of it never gives way, so only its report keeps to half the chat", () => {
  columnWidth(null);
  show({ questions: [question(5, "w1")], chat: { feed: 100, height: 360, loaded: true } });
  const sizes: Record<string, number> = { "waiting-tabs-row": 36, "waiting-head": 42, "waiting-foot": 200 };
  FakeResizeObserver.resize(
    () => 800,
    (target) => Object.entries(sizes).find(([name]) => target.classList.contains(name))?.[1] ?? 0,
  );
  // styles.css: the report at most half the chat less the tabs, the head, the footer and the
  // panel's borders, and at least 56 px.
  expect(card().classList.contains("sized")).toBe(false);
  expect(card().style.getPropertyValue("--waiting-max")).toBe("180px");
  expect(card().style.getPropertyValue("--waiting-rest")).toBe("280px");
});

// The recommendation's splitter (docs/design/ui.md, The waiting card).
const recSplitter = () => within(card()).queryByRole("separator", { name: "Resize the recommendation" });
const recText = () => card().querySelector(".rec-text") as HTMLElement;

// The recommendation's whole text `text` high in its box `box` high, and the report `report`
// high, as laid out.
function recLaidOut(text: number, report = 300, box = 82) {
  const sizes: Record<string, number> = { "rec-text-body": text, "rec-text": box, "waiting-scroll": report };
  FakeResizeObserver.resize(
    () => 800,
    (target) => Object.entries(sizes).find(([name]) => target.classList.contains(name))?.[1] ?? 0,
  );
}

test("in the chat a given recommendation has a splitter with no tooltip; the keys set its text's height, kept for every card", () => {
  columnWidth(null);
  show({ questions: [], gates: [GATE_RECOMMENDED], chat: IN_CHAT });
  recLaidOut(400);
  const edge = recSplitter()!;
  expect(edge.hasAttribute("title")).toBe(false);
  expect(within(card()).getByRole("separator", { name: "Resize the card" }).hasAttribute("title")).toBe(false);
  expect(edge.getAttribute("aria-valuenow")).toBe("82"); // 4 lines
  fireEvent.keyDown(edge, { key: "ArrowUp" });
  expect(recText().style.getPropertyValue("--adv")).toBe("122px");
  expect(localStorage.getItem("lado.recommendationHeight")).toBe("122");
  cleanup();
  show({ questions: [question(5, "w1", { recommendation: given("short", "a long text") })], chat: IN_CHAT });
  expect(recText().style.getPropertyValue("--adv")).toBe("122px"); // another card, the same height
  fireEvent.doubleClick(recSplitter()!);
  expect(recText().style.getPropertyValue("--adv")).toBe("");
  expect(localStorage.getItem("lado.recommendationHeight")).toBeNull();
});

test("the recommendation's splitter goes no higher than its whole text, nor than leaves the report its least", () => {
  columnWidth(null);
  show({ questions: [], gates: [GATE_RECOMMENDED], chat: IN_CHAT });
  recLaidOut(130, 400);
  expect(recSplitter()!.getAttribute("aria-valuemax")).toBe("130");
  recLaidOut(900, 100); // the report has 44 px above its least
  expect(recSplitter()!.getAttribute("aria-valuemax")).toBe("126");
  fireEvent.keyDown(recSplitter()!, { key: "ArrowUp" });
  expect(recText().style.getPropertyValue("--adv")).toBe("122px");
  recLaidOut(900, 60, 122); // the report gave the text its 40 px
  expect(recSplitter()!.getAttribute("aria-valuemax")).toBe("126");
  fireEvent.keyDown(recSplitter()!, { key: "ArrowUp" });
  expect(recText().style.getPropertyValue("--adv")).toBe("126px");
});

test("past the report's least, the recommendation's splitter takes what the feed can give, down to its least", () => {
  columnWidth(null);
  show({ questions: [], gates: [GATE_RECOMMENDED], chat: { feed: 200, loaded: true } });
  recLaidOut(900, 56); // the report at its least; the feed has 40 px over its 160
  expect(recSplitter()!.getAttribute("aria-valuemax")).toBe("122");
});

test("with no report the recommendation's splitter takes only what the feed can give", () => {
  columnWidth(null);
  const noNote = { ...GATE_RECOMMENDED, note: "", note_body: "" };
  show({ questions: [], gates: [noNote], chat: { feed: 200, loaded: true } });
  recLaidOut(900); // the feed has 40 px over its 160
  expect(recSplitter()!.getAttribute("aria-valuemax")).toBe("122");
});

test("in the expanded card with no report the recommendation's splitter goes up to the whole text", () => {
  columnWidth(null);
  const noNote = { ...GATE_RECOMMENDED, note: "", note_body: "" };
  show({ questions: [], gates: [noNote], chat: { feed: 200, loaded: true } });
  fireEvent.click(iconButton("Expand the card"));
  recLaidOut(400); // the feed is hidden: nothing to give, the panel's room is the card's
  expect(recSplitter()!.getAttribute("aria-valuemax")).toBe("400");
  cleanup();
  columnWidth(null);
  show({ questions: [], gates: [GATE_RECOMMENDED], chat: { feed: 200, loaded: true } });
  fireEvent.click(iconButton("Expand the card"));
  recLaidOut(900, 156); // with a report that fills the card, the room is what it gives
  expect(recSplitter()!.getAttribute("aria-valuemax")).toBe("182");
});

test("a recommendation whose text is a line has no splitter, nothing to drag, and a line over the footer", () => {
  columnWidth(null);
  show({ questions: [], gates: [GATE_RECOMMENDED], chat: IN_CHAT });
  recLaidOut(21); // a line and its rounding
  expect(recSplitter()).toBeNull();
  expect(card().querySelector(".waiting-foot")!.classList.contains("ruled")).toBe(true);
  recLaidOut(41); // two lines
  expect(recSplitter()!.getAttribute("aria-valuemax")).toBe("41");
  expect(card().querySelector(".waiting-foot")!.classList.contains("ruled")).toBe(false);
});

test("no splitter without a given recommendation, nor on Needs you", () => {
  show({ questions: [], gates: [gate(1, "ship/x", "2026-10-03T12:00:06.000Z")], chat: IN_CHAT });
  expect(recSplitter()).toBeNull();
  cleanup();
  show({ questions: [], gates: [{ ...GATE_RECOMMENDED, recommendation: { ...given(null), state: "asked", text: "" } }], chat: IN_CHAT });
  expect(recSplitter()).toBeNull();
  cleanup();
  show({ questions: [], gates: [GATE_RECOMMENDED] });
  expect(recSplitter()).toBeNull();
  expect(recText().hasAttribute("tabindex")).toBe(false);
});

test("on a phone the recommendation's text opens on 2 lines", () => {
  FakeScreen.phone();
  columnWidth(null);
  show({ questions: [], gates: [GATE_RECOMMENDED], chat: IN_CHAT });
  recLaidOut(400);
  expect(recSplitter()!.getAttribute("aria-valuenow")).toBe("42");
});

test("on a computer an open field leaves the composer as it is", () => {
  FakeScreen.computer();
  const fold = vi.fn();
  show({ questions: [question(5, "w1")], chat: IN_CHAT, onFold: fold });
  fireEvent.click(within(card()).getByRole("button", { name: "Other…" }));
  fireEvent.change(within(card()).getByRole("textbox", { name: "Your own answer" }), { target: { value: "mine" } });
  fireEvent.click(within(card()).getByRole("button", { name: "Skip" }));
  expect(fold).not.toHaveBeenCalledWith(expect.objectContaining({ line: expect.anything() }));
});

test("on a phone an open field in focus folds the composer with the question's line; its link closes the field and keeps its words", () => {
  FakeScreen.phone();
  const fold = vi.fn();
  show({ questions: [question(5, "w1")], chat: IN_CHAT, onFold: fold });
  fireEvent.click(within(card()).getByRole("button", { name: "Other…" }));
  const own = () => within(card()).queryByRole("textbox", { name: "Your own answer" }) as HTMLTextAreaElement | null;
  fireEvent.change(own()!, { target: { value: "keep the worker" } });
  const reported = fold.mock.lastCall?.[0] as Fold;
  expect(reported.line).toBe("Answering question #5 above · ");
  act(() => reported.write!());
  expect(own()).toBeNull();
  expect(fold).toHaveBeenLastCalledWith(null);
  fireEvent.click(within(card()).getByRole("button", { name: "Other…" }));
  expect(own()!.value).toBe("keep the worker");
});

test("on a phone the fold's link leaves a skipped question without choices skipped, its comment kept", async () => {
  FakeScreen.phone();
  const fold = vi.fn();
  show({ questions: [question(5, "w1", { choices: [] })], chat: IN_CHAT, onFold: fold });
  fireEvent.click(within(card()).getByRole("button", { name: "Skip" }));
  fireEvent.change(within(card()).getByRole("textbox", { name: "Why you skip it (optional)" }), { target: { value: "not now" } });
  act(() => fold.mock.lastCall?.[0].write());
  expect((within(card()).getByRole("textbox", { name: "Why you skip it (optional)" }) as HTMLTextAreaElement).value).toBe("not now");
  fireEvent.click(send());
  await waitFor(() => expect(posted[0]?.body).toEqual({ answers: [{ question: 5, skip: true, text: "not now" }] }));
});

test("on a phone a skip's field folds the composer too, and a choice does not", () => {
  FakeScreen.phone();
  const fold = vi.fn();
  show({ questions: [question(5, "w1")], chat: IN_CHAT, onFold: fold });
  fireEvent.click(within(card()).getByRole("button", { name: "short" }));
  expect(fold).not.toHaveBeenCalledWith(expect.objectContaining({ line: expect.anything() }));
  fireEvent.click(within(card()).getByRole("button", { name: "Skip" }));
  expect(fold.mock.lastCall?.[0].line).toBe("Answering question #5 above · ");
});

test("on a phone the fold names the first open field and its link closes all of the tab's, so the composer comes back", () => {
  FakeScreen.phone();
  const fold = vi.fn();
  show({ questions: [question(5, "w1"), question(6, "w1")], chat: IN_CHAT, onFold: fold });
  const [one, two] = within(card()).getAllByRole("listitem");
  fireEvent.click(within(two).getByRole("button", { name: "Other…" }));
  fireEvent.click(within(one).getByRole("button", { name: "Skip" }));
  expect(fold.mock.lastCall?.[0].line).toBe("Answering question #5 above · ");
  act(() => fold.mock.lastCall?.[0].write());
  expect(fold).toHaveBeenLastCalledWith(null);
});

test("on a phone the composer does not fold on another tab, in the expanded or minimized card, nor in a stopped session", () => {
  FakeScreen.phone();
  const fold = vi.fn();
  const gated = { questions: [question(5, "w1")], gates: [gate(1, "ship/x", "2026-10-03T12:00:06.000Z")], chat: IN_CHAT, onFold: fold };
  const { rerender } = show(gated);
  fireEvent.click(within(card()).getByRole("button", { name: "Other…" }));
  expect(fold.mock.lastCall?.[0]?.line).toBe("Answering question #5 above · ");
  fireEvent.click(tab("ship/x 1"));
  expect(fold).toHaveBeenLastCalledWith(null);
  fireEvent.click(tab("w1 1"));
  expect(fold.mock.lastCall?.[0]?.line).toBe("Answering question #5 above · ");
  fireEvent.click(iconButton("Expand the card"));
  expect(fold).toHaveBeenLastCalledWith(null);
  fireEvent.click(iconButton("Collapse the card"));
  fireEvent.click(iconButton("Minimize the card"));
  expect(fold).toHaveBeenLastCalledWith(null);
  fireEvent.click(iconButton("Restore the card")); // the focus on Minimize: no fold
  expect(fold).toHaveBeenLastCalledWith(null);
  act(() => within(card()).getByRole("textbox", { name: "Your own answer" }).focus());
  expect(fold.mock.lastCall?.[0]?.line).toBe("Answering question #5 above · ");
  rerender(<Card {...gated} stopped />); // stopped with the field open
  expect(fold).toHaveBeenLastCalledWith(null);
});

test("on a phone a quote closes the open field as the link does, its words kept", () => {
  FakeScreen.phone();
  const fold = vi.fn();
  show({ questions: [question(5, "w1")], chat: IN_CHAT, onFold: fold });
  fireEvent.click(within(card()).getByRole("button", { name: "Other…" }));
  fireEvent.change(within(card()).getByRole("textbox", { name: "Your own answer" }), { target: { value: "mine" } });
  act(() => sendQuote("s", "> A", () => {}));
  expect(within(card()).queryByRole("textbox", { name: "Your own answer" })).toBeNull();
  expect(fold).toHaveBeenLastCalledWith(null);
  fireEvent.click(within(card()).getByRole("button", { name: "Skip" }));
  expect((within(card()).getByRole("textbox", { name: "Why you skip it (optional)" }) as HTMLTextAreaElement).value).toBe("mine");
  takePending("s");
});
