import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "../i18n/helpers.ts";

export type AssistantContext =
  | { kind: "topic"; name: string }
  | { kind: "knowledge" }
  | { kind: "library" }
  | null;

export function assistantSuggestions(
  context: AssistantContext,
  ui: UILanguage = getUILanguage(),
): readonly string[] | undefined {
  const suggestions = MESSAGES[ui].chat.suggestions;
  if (context?.kind === "topic") {
    const name = context.name;
    return [
      formatMessage(suggestions.topic1, { name }),
      formatMessage(suggestions.topic2, { name }),
      formatMessage(suggestions.topic3, { name }),
    ];
  }
  if (context?.kind === "knowledge") {
    return [suggestions.knowledge1, suggestions.knowledge2];
  }
  return undefined;
}
