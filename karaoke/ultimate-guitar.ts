import convert from "./music-markdown/src/lib/asciitab.ts";

const ADDRESS = /https:\/\/[^\s/]+\/\S+/;
const ENTITIES: Record<string, string> = {
  quot: '"',
  "#039": "'",
  "#39": "'",
  lt: "<",
  gt: ">",
  amp: "&",
};

/** Gets a song as Music Markdown, from text with an Ultimate Guitar address in it. */
export async function importSong(text: string) {
  const address = ADDRESS.exec(text)?.[0];
  if (!address || !isUltimateGuitar(address)) {
    throw new Error("That isn't a link to a song on Ultimate Guitar.");
  }
  const response = await fetch(address);
  if (!response.ok) {
    throw new Error(`Ultimate Guitar couldn't find it (${response.status}).`);
  }
  return parsePage(await response.text());
}

function isUltimateGuitar(address: string) {
  return (
    URL.canParse(address) &&
    `.${new URL(address).hostname}`.endsWith(".ultimate-guitar.com")
  );
}

function parsePage(page: string) {
  const store = /class="js-store" data-content="([^"]*)"/.exec(page)?.[1];
  const data = store && JSON.parse(unescape(store)).store?.page?.data;
  const content = data?.tab_view?.wiki_tab?.content;
  if (!content) {
    throw new Error("There are no chords on that page. Try a Chords version.");
  }
  const name = `${data.tab.song_name} - ${data.tab.artist_name}`.replace(
    /[<>:"/\\|?*]/g,
    "",
  );
  const video = /(?:v=|youtu\.be\/)([\w-]{11})/.exec(
    data.tab.recording?.video_urls?.join(" ") ?? "",
  )?.[1];
  const capo = data.tab_view.meta?.capo;
  const song = convert(content.replace(/\[\/?(?:ch|tab)\]/g, ""));
  const markdown = [
    video ? `---\nyouTubeId: ${video}\n---` : "---\n---",
    `# ${name}`,
    ...(capo ? [`Capo on ${capo}`] : []),
    withoutNotes(song),
  ].join("\n\n");
  return { name, markdown: `${markdown.trimEnd()}\n` };
}

/** Leaves out what's written before the song starts. */
function withoutNotes(song: string) {
  return song.slice(Math.max(0, song.search(/^(## |c1: |```)/m)));
}

function unescape(text: string) {
  return text.replace(
    /&([\w#]+);/g,
    (entity, name) => ENTITIES[name] ?? entity,
  );
}
