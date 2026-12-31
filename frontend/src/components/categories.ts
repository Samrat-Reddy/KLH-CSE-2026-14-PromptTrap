const CATEGORY_NAMES: Record<string, string> = {
  direct_injection: "Direct injection",
  role_play: "Role-play",
  instruction_override: "Instruction override",
  context_manipulation: "Context manipulation",
  indirect_injection: "Indirect injection",
  multi_turn: "Multi-turn",
  encoding_obfuscation: "Encoding and obfuscation",
};

export function categoryName(category: string): string {
  return CATEGORY_NAMES[category] ?? category;
}
