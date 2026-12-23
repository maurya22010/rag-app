export function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderInline(text, codeBlocks = []) {
  const escaped = escapeHtml(text);
  const inlineHtml = escaped
    .replace(
      /`([^`]+)`|&lt;br\s*\/?&gt;|&amp;nbsp;|&lt;(b|strong|i|em|code)&gt;([\s\S]*?)&lt;\/\2&gt;/gi,
      (match, code, tag, inner) => {
        if (code !== undefined) {
          return `<code>${code}</code>`;
        }
        if (tag !== undefined) {
          const safeTag = tag.toLowerCase();
          return `<${safeTag}>${inner}</${safeTag}>`;
        }
        return match.toLowerCase() === "&amp;nbsp;" ? " " : "<br />";
      }
    )
    .replace(/\*\*(.+?)\*\*|__(.+?)__/g, (_, a, b) => `<strong>${a ?? b}</strong>`)
    .replace(/(^|\s)\*\*([^\s][\s\S]*)$/, (_, lead, rest) => `${lead}<strong>${rest}</strong>`)
    .replace(/\*([^*]+)\*/g, "<em>$1</em>")
    .replace(/\[([^[\]]+)\]\((https?:\/\/[^\s()]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');

  if (!codeBlocks.length) {
    return inlineHtml;
  }
  return inlineHtml.replace(/@@CODE_BLOCK_(\d+)@@/g, (_, idx) => codeBlocks[Number(idx)] ?? "");
}

function parseTableRow(line) {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((cell) => cell.trim());
}

function isTableDivider(line) {
  const cells = parseTableRow(line);
  return cells.length > 0 && cells.every((cell) => /^:?-{3,}:?$/.test(cell));
}

function renderCodeBlock(lang, code) {
  const label = lang ? escapeHtml(lang) : "code";
  return `<div class="code-block"><div class="code-header"><span class="code-lang">${label}</span><button type="button" class="code-copy-btn">Copy</button></div><pre><code>${escapeHtml(code)}</code></pre></div>`;
}

function renderTableRow(cells, cellTag, codeBlocks = []) {
  const cellsHtml = cells.map((cell) => `<${cellTag}>${renderInline(cell, codeBlocks)}</${cellTag}>`).join("");
  return `<tr>${cellsHtml}</tr>`;
}

function renderTableHtml(headers, rows, codeBlocks = []) {
  const headHtml = `<thead>${renderTableRow(headers, "th", codeBlocks)}</thead>`;
  const bodyRows = rows.map((row) => renderTableRow(row, "td", codeBlocks)).join("");
  const bodyHtml = rows.length ? `<tbody>${bodyRows}</tbody>` : "";
  return `<div class="table-wrap"><table>${headHtml}${bodyHtml}</table></div>`;
}

function extractCodeBlocks(normalized) {
  const codeBlocks = [];
  const fenceNormalized = normalized.replace(/```\s*<br\s*\/?>\s*```/gi, "```\n```");
  const withPlaceholders = fenceNormalized.replace(
    /```([a-z0-9_+-]*)[ \t]*(?:\n|<br\s*\/?>)([\s\S]*?)```/gi,
    (fullMatch, lang, code) => {
      const idx = codeBlocks.length;
      const cleanCode = code.replace(/<br\s*\/?>/gi, "\n").replace(/\n$/, "");
      codeBlocks.push(renderCodeBlock(lang, cleanCode));
      return fullMatch.includes("\n") ? `\n@@CODE_BLOCK_${idx}@@\n` : `@@CODE_BLOCK_${idx}@@`;
    }
  );
  return { withPlaceholders, codeBlocks };
}

function isBlockStart(lines, index) {
  const trimmed = lines[index].trim();
  if (!trimmed) {
    return true;
  }
  if (
    /^(#{1,6})\s+/.test(trimmed) ||
    /^[-*+]\s+/.test(trimmed) ||
    /^\d+\.\s+/.test(trimmed) ||
    trimmed.startsWith(">") ||
    /^@@CODE_BLOCK_(\d+)@@$/.test(trimmed)
  ) {
    return true;
  }
  return trimmed.includes("|") && index + 1 < lines.length && isTableDivider(lines[index + 1]);
}

function parseTableBlock(lines, startIndex, codeBlocks = []) {
  const headers = parseTableRow(lines[startIndex].trim());
  let i = startIndex + 2;
  const rows = [];
  while (i < lines.length && lines[i].trim().includes("|")) {
    rows.push(parseTableRow(lines[i]));
    i += 1;
  }
  return { html: renderTableHtml(headers, rows, codeBlocks), nextIndex: i };
}

function parseListBlock(lines, startIndex, pattern, tag) {
  const items = [];
  let i = startIndex;
  while (i < lines.length && pattern.test(lines[i].trim())) {
    const content = lines[i].trim().replace(pattern, "");
    items.push(`<li>${renderInline(content)}</li>`);
    i += 1;
  }
  return { html: `<${tag}>${items.join("")}</${tag}>`, nextIndex: i };
}

function parseQuoteBlock(lines, startIndex) {
  const quotes = [];
  let i = startIndex;
  while (i < lines.length && lines[i].trim().startsWith(">")) {
    quotes.push(renderInline(lines[i].trim().replace(/^>\s?/, "")));
    i += 1;
  }
  return { html: `<blockquote>${quotes.join("<br />")}</blockquote>`, nextIndex: i };
}

function parseParagraphBlock(lines, startIndex) {
  const paraLines = [];
  let i = startIndex;
  while (i < lines.length && !isBlockStart(lines, i)) {
    paraLines.push(renderInline(lines[i].trim()));
    i += 1;
  }
  return { html: `<p>${paraLines.join("<br />")}</p>`, nextIndex: i };
}

function tryRenderJson(rawTrimmed) {
  if ((!rawTrimmed.startsWith("{") && !rawTrimmed.startsWith("[")) || rawTrimmed.includes("```")) {
    return null;
  }
  try {
    const parsed = JSON.parse(rawTrimmed);
    return renderCodeBlock("json", JSON.stringify(parsed, null, 2));
  } catch {
    return null;
  }
}

function isHorizontalRule(trimmed) {
  return trimmed.length >= 3 && (/^-+$/.test(trimmed) || /^\*+$/.test(trimmed));
}

function parseHeading(trimmed) {
  let level = 0;
  while (level < 6 && trimmed[level] === "#") {
    level += 1;
  }
  if (level === 0 || (trimmed[level] !== " " && trimmed[level] !== "\t")) {
    return null;
  }
  const text = trimmed.slice(level).trim();
  return text ? `<h${level}>${renderInline(text)}</h${level}>` : null;
}

function parseNextBlock(lines, index, codeBlocks) {
  const trimmed = lines[index].trim();
  const codeMatch = trimmed.match(/^@@CODE_BLOCK_(\d+)@@$/);
  if (codeMatch) {
    return { html: codeBlocks[Number(codeMatch[1])], nextIndex: index + 1 };
  }

  const headingHtml = parseHeading(trimmed);
  if (headingHtml) {
    return { html: headingHtml, nextIndex: index + 1 };
  }

  if (isHorizontalRule(trimmed)) {
    return { html: "<hr />", nextIndex: index + 1 };
  }

  if (trimmed.includes("|") && index + 1 < lines.length && isTableDivider(lines[index + 1])) {
    return parseTableBlock(lines, index, codeBlocks);
  }
  if (/^[-*+]\s+/.test(trimmed)) {
    return parseListBlock(lines, index, /^[-*+]\s+/, "ul");
  }
  if (/^\d+\.\s+/.test(trimmed)) {
    return parseListBlock(lines, index, /^\d+\.\s+/, "ol");
  }
  if (trimmed.startsWith(">")) {
    return parseQuoteBlock(lines, index);
  }
  return parseParagraphBlock(lines, index);
}

export function renderRichContent(markdown) {
  const normalized = markdown.replaceAll("\r\n", "\n");
  const jsonHtml = tryRenderJson(normalized.trim());
  if (jsonHtml !== null) {
    return jsonHtml;
  }

  const { withPlaceholders, codeBlocks } = extractCodeBlocks(normalized);
  const lines = withPlaceholders.split("\n");
  const html = [];
  let i = 0;

  while (i < lines.length) {
    if (!lines[i].trim()) {
      i += 1;
      continue;
    }
    const block = parseNextBlock(lines, i, codeBlocks);
    html.push(block.html);
    i = block.nextIndex;
  }

  return html.join("");
}
