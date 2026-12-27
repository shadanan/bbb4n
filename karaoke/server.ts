import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { writeFile } from "node:fs/promises";
import { createServer, type IncomingMessage } from "node:http";
import { join } from "node:path";
import { promisify } from "node:util";
import { importSong } from "./ultimate-guitar.ts";

const REPO = "shadanan/bbb4n";
const FOLDER = join(import.meta.dirname, "..");
const BRANCH = await git("branch", "--show-current");
const { PORT = "8090" } = process.env;
const LONGEST_REQUEST = 10_000;
const LONGEST_LOGGED = 200;

/** Songs added since the server started, in order. */
const songs = new Set<string>();

/** The save that's running, as Git can only do one at a time. */
let saving: Promise<unknown> = Promise.resolve();

createServer(async (request, response) => {
  const respond = (status: number, problem?: string) =>
    response
      .writeHead(status, { "Content-Type": "text/html; charset=utf-8" })
      .end(page(problem));

  // Scanners try many addresses on any public server.
  if (request.url !== "/") return response.writeHead(404).end();
  if (request.method !== "POST") return respond(200);
  let link = "";
  try {
    link = await readLink(request);
    const { name, markdown } = await importSong(link);
    const saved = saving.then(() => save(name, markdown));
    saving = saved.catch(() => {});
    await saved;
    songs.add(name);
    console.log(`Added ${name}`);
    response.writeHead(303, { Location: "/" }).end();
  } catch (error) {
    const { message, cause = "" } = error as Error;
    const sender = request.headers["x-forwarded-for"];
    // As JSON, so it stays on one line and can't control the terminal.
    const sent = JSON.stringify(link.slice(0, LONGEST_LOGGED));
    console.error(`Couldn't add ${sent} from ${sender}: ${message}`, cause);
    respond(400, message);
  }
}).listen(Number(PORT), "127.0.0.1", () =>
  console.log(`http://localhost:${PORT}`),
);

async function readLink(request: IncomingMessage) {
  let body = "";
  for await (const chunk of request) {
    body += chunk;
    if (body.length > LONGEST_REQUEST) throw new Error("That's too long.");
  }
  return new URLSearchParams(body).get("link") ?? "";
}

/** Commits a song, unless there's already one with its name. */
async function save(name: string, markdown: string) {
  const file = `${name}.md`;
  await git("pull", "--rebase");
  if (!existsSync(join(FOLDER, file))) {
    await writeFile(join(FOLDER, file), markdown);
    await git("add", "--", file);
    await git("commit", "-m", `Import ${name}`, "--", file);
  }
  // Even if it was there, as an earlier push may have failed.
  await git("push");
}

async function git(...command: string[]) {
  try {
    const run = await promisify(execFile)("git", command, { cwd: FOLDER });
    return run.stdout.trim();
  } catch (cause) {
    throw new Error("The song couldn't be saved. Try again.", { cause });
  }
}

function page(problem = "") {
  const list = [...songs].map((name) => {
    const path = encodeURIComponent(`${name}.md`);
    const address = `https://musicmd.app/repos/${REPO}/viewer/${BRANCH}/${path}`;
    return `<li><a href="${address}">${escape(name)}</a></li>`;
  });
  return `<!doctype html>
<html lang="en">
  <head>
    <title>Karaoke</title>
    <meta name="viewport" content="width=device-width" />
    <style>
      :root { color-scheme: light dark; font: 1.125rem system-ui; }
      body { max-width: 32rem; margin: 2rem auto; padding: 0 1rem; }
      form { display: flex; gap: 0.5rem; }
      input { flex: 1; min-width: 0; }
      input, button { font: inherit; padding: 0.5rem 0.75rem; }
      li { padding: 0.5rem 0; }
    </style>
  </head>
  <body>
    <h1>Karaoke</h1>
    <p>Paste a link to a song on <a href="https://www.ultimate-guitar.com" target="_blank">Ultimate Guitar</a>.</p>
    <form method="post" onsubmit="this.querySelector('button').disabled = true">
      <input name="link" aria-label="Link" required autocomplete="off" />
      <button>Add</button>
    </form>
    ${problem && `<p role="alert">${escape(problem)}</p>`}
    <ol>${list.join("")}</ol>
  </body>
</html>`;
}

function escape(text: string) {
  return text.replace(
    /[&<>"]/g,
    (character) => `&#${character.charCodeAt(0)};`,
  );
}
