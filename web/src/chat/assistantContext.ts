export type AssistantContext =
  | { kind: "topic"; name: string }
  | { kind: "knowledge" }
  | { kind: "library" }
  | null;

export function assistantSuggestions(context: AssistantContext): readonly string[] | undefined {
  if (context?.kind === "topic") {
    const name = context.name;
    return [
      `在「${name}」里，我读过的论文主要用了哪些方法？`,
      `「${name}」里哪几篇最值得我先精读？为什么？`,
      `「${name}」相关论文的结论有没有互相矛盾的地方？`,
    ];
  }
  if (context?.kind === "knowledge") {
    return ["我在学的概念里，哪些容易混淆？", "用我读过的论文举例，解释一个我在学的概念"];
  }
  return undefined;
}
