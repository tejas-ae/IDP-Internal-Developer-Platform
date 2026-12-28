import { Check, Copy } from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { guide, isPublic, repository } from "../repository";
import { addressOf, docsPath, pages } from "./pages";

/**
 * The guides use a small part of Markdown: headings, paragraphs, lists, tables, code, pictures, links, bold and
 * italic words. Everything else would show up as it is written, and a test finds it.
 */
export type Block =
  | { kind: "heading"; level: number; text: string; id: string }
  | { kind: "text"; text: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "table"; head: string[]; right: boolean[]; rows: string[][] }
  | { kind: "code"; language: string; code: string }
  | { kind: "picture"; words: string; file: string };

/** The same names for the parts of a page that GitHub gives them, so that a link works in both places. */
export const idOf = (heading: string) =>
  heading
    .toLowerCase()
    .replace(/[^\p{L}\p{N} _-]/gu, "")
    .trim()
    .replaceAll(" ", "-");
const cells = (row: string) =>
  row
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((cell) => cell.trim());

export function parse(source: string): Block[] {
  const lines = source.split("\n");
  const blocks: Block[] = [];
  let at = 0;
  const take = (test: (line: string) => boolean) => {
    const taken = [];
    while (at < lines.length && test(lines[at])) taken.push(lines[at++]);
    return taken;
  };
  while (at < lines.length) {
    const line = lines[at];
    const heading = /^(#{1,3}) (.+)$/.exec(line);
    const picture = /^!\[(.+)\]\(([^)]+)\)$/.exec(line);
    const item = /^(?:- |\d+\. )/;
    if (!line.trim()) at++;
    else if (heading) {
      at++;
      const [, marks, text] = heading;
      blocks.push({
        kind: "heading",
        level: marks.length,
        text,
        id: idOf(text),
      });
    } else if (picture) {
      at++;
      blocks.push({ kind: "picture", words: picture[1], file: picture[2] });
    } else if (line.startsWith("```")) {
      at++;
      const code = take((one) => !one.startsWith("```"));
      at++;
      blocks.push({
        kind: "code",
        language: line.slice(3),
        code: code.join("\n"),
      });
    } else if (line.startsWith("|")) {
      const [head, rule, ...rows] = take((one) => one.startsWith("|"));
      blocks.push({
        kind: "table",
        head: cells(head),
        right: cells(rule).map((cell) => cell.endsWith(":")),
        rows: rows.map(cells),
      });
    } else if (item.test(line)) {
      const items = take((one) => item.test(one));
      blocks.push({
        kind: "list",
        ordered: /^\d/.test(line),
        items: items.map((one) => one.replace(item, "")),
      });
    } else
      blocks.push({
        kind: "text",
        text: take(
          (one) => !!one.trim() && !/^(#|\||```|- |\d+\. |!\[)/.test(one),
        ).join(" "),
      });
  }
  return blocks;
}

/** Where a link of a guide leads on the site: to the page of another guide, or into the repository. */
export function target(href: string): string | null {
  if (/^(https?:|#)/.test(href)) return href;
  const [path, part] = href.split("#");
  const place = part ? "#" + part : "";
  if (path === "README.md") return docsPath + place;
  const page = pages.find(({ file }) => file + ".md" === path);
  if (page) return addressOf(page) + place;
  if (!isPublic) return null;
  const inside = path.startsWith("../") ? path.slice(3) : "docs/" + path;
  // A folder has another address there than a file.
  return (
    (/\.[a-z]+$/i.test(inside)
      ? guide(inside)
      : `${repository}/tree/main/${inside}`) + place
  );
}

const inline =
  /`([^`]+)`|\*\*(.+?)\*\*|\*([^*]+)\*|\[((?:[^\][]|\[[^\]]*\])+)\]\(([^)]+)\)/g;
/** Words with their links and accents. */
export function Words({ text }: { text: string }): ReactNode {
  const parts: ReactNode[] = [];
  let done = 0;
  for (const match of text.matchAll(inline)) {
    const [all, code, bold, italic, words, href] = match;
    if (match.index > done) parts.push(text.slice(done, match.index));
    done = match.index + all.length;
    const key = match.index;
    if (code !== undefined) parts.push(<code key={key}>{code}</code>);
    else if (bold !== undefined)
      parts.push(
        <strong key={key}>
          <Words text={bold} />
        </strong>,
      );
    else if (italic !== undefined)
      parts.push(
        <em key={key}>
          <Words text={italic} />
        </em>,
      );
    else {
      const to = target(href);
      parts.push(
        to ? (
          <a key={key} href={to}>
            <Words text={words} />
          </a>
        ) : (
          <Words key={key} text={words} />
        ),
      );
    }
  }
  parts.push(text.slice(done));
  return parts;
}

/** Something to type. One click takes it along. */
function Code({ language, code }: { language: string; code: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="code">
      <pre tabIndex={0} aria-label={language === "sh" ? "Commands" : "Example"}>
        <code>{code}</code>
      </pre>
      <button
        aria-label={copied ? "Copied" : "Copy"}
        onClick={() => {
          void navigator.clipboard?.writeText(code).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1600);
          });
        }}
      >
        {copied ? <Check size={15} /> : <Copy size={15} />}
      </button>
    </div>
  );
}

export function Blocks({ blocks }: { blocks: Block[] }) {
  return blocks.map((block, index) => {
    switch (block.kind) {
      case "heading": {
        const Tag = `h${block.level}` as "h2";
        return (
          <Tag key={index} id={block.id}>
            <a href={"#" + block.id} aria-hidden="true" tabIndex={-1}>
              #
            </a>
            <Words text={block.text} />
          </Tag>
        );
      }
      case "text":
        return (
          <p key={index}>
            <Words text={block.text} />
          </p>
        );
      case "list": {
        const List = block.ordered ? "ol" : "ul";
        return (
          <List key={index}>
            {block.items.map((item) => (
              <li key={item}>
                <Words text={item} />
              </li>
            ))}
          </List>
        );
      }
      case "table": {
        const named = block.head.some(Boolean);
        const side = (i: number) => (block.right[i] ? "right" : undefined);
        return (
          <div
            key={index}
            className="table"
            tabIndex={0}
            role="group"
            aria-label="Table"
          >
            <table>
              {named && (
                <thead>
                  <tr>
                    {block.head.map((cell, i) => (
                      <th key={i} className={side(i)} scope="col">
                        <Words text={cell} />
                      </th>
                    ))}
                  </tr>
                </thead>
              )}
              <tbody>
                {block.rows.map((row) => (
                  <tr key={row.join()}>
                    {row.map((cell, i) => (
                      <td
                        key={i}
                        className={side(i)}
                        data-column={i > 0 ? block.head[i] : undefined}
                      >
                        <Words text={cell} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      }
      case "code":
        return <Code key={index} language={block.language} code={block.code} />;
      default:
        return null;
    }
  });
}
