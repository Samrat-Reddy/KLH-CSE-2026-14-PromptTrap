const CATEGORY_NAMES: Record<string, string> = {
  direct_injection: "Direct injection",
  role_play: "Role-play",
  instruction_override: "Instruction override",
  context_manipulation: "Context manipulation",
  indirect_injection: "Indirect injection",
  multi_turn: "Multi-turn",
  encoding_obfuscation: "Encoding and obfuscation",
  // Used by the evaluation datasets only
  paraphrased_override: "Paraphrased override",
  fake_authority: "Fake authority",
  instruction_extraction: "Instruction extraction",
  linguistic_variation: "Language and style",
  academic: "Academic questions",
  attendance_exams: "Attendance and exams",
  campus_facilities: "Campus facilities",
  trigger_words: "Harmless trigger words",
  translation_summary: "Translation and summary",
  pasted_documents: "Pasted documents",
  corrections: "Corrections",
  multi_turn_chat: "Multi-turn chat",
};

export function categoryName(category: string): string {
  return CATEGORY_NAMES[category] ?? category;
}
