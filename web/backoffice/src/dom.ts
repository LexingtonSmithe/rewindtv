// A little DOM help for the back office's steps: plain elements, no framework (back-office design 4).

type Child = Node | string | number | null | undefined | false;
type Attrs = Record<string, string | number | boolean | null | undefined | EventListener>;

/** An element with its attributes (`class`, `on<event>` handlers, `true` for a bare attribute) and children. */
export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs: Attrs = {},
  ...children: Child[]
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (typeof value === 'function') node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = String(value);
    else if (key === 'value') (node as HTMLInputElement).value = String(value);
    else node.setAttribute(key, value === true ? '' : String(value));
  }
  fill(node, ...children);
  return node;
}

/** Put these children in a node, in place of what was there. */
export function fill(node: Element, ...children: Child[]): void {
  node.replaceChildren(
    ...children
      .filter((c): c is Node | string | number => c !== null && c !== undefined && c !== false)
      .map((c) => (typeof c === 'number' ? String(c) : c)),
  );
}

/** Set an input's value unless the owner is typing in it. */
export function setValue(input: HTMLInputElement | HTMLSelectElement, value: string): void {
  if (document.activeElement !== input && input.value !== value) input.value = value;
}

/** Set a multiple select's chosen values unless the owner is in it. */
export function setChosen(select: HTMLSelectElement, values: readonly string[]): void {
  if (document.activeElement === select) return;
  for (const option of Array.from(select.options)) option.selected = values.includes(option.value);
}

export function chosen(select: HTMLSelectElement): string[] {
  return Array.from(select.selectedOptions).map((o) => o.value);
}

export function show(node: HTMLElement, visible: boolean): void {
  node.hidden = !visible;
}
