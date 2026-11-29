/**
 * Minimal DOM helpers. All text goes through textContent, never innerHTML, so AI output cannot inject markup.
 */

const SVG_NS = "http://www.w3.org/2000/svg";

export const $ = (id) => document.getElementById(id);

/** Create an element with an optional class and text. */
export function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

/** Create an SVG element with attributes (values are set as attributes, never parsed as markup). */
export function svg(tag, attributes = {}, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value));
  if (text !== undefined) node.textContent = text;
  return node;
}

/** Replace all children of `parent` with `children`. */
export function fill(parent, children) {
  parent.replaceChildren(...children);
}

/** Show a message in an element, or hide it when the message is empty. */
export function showMessage(node, message) {
  node.textContent = message || "";
  node.hidden = !message;
}
