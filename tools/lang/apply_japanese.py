#!/usr/bin/env python3
"""Patch a Liberty Pro Max kit directory to enable native Japanese support."""

import argparse
import os
import sys


def patch_language_h(path: str) -> None:
    with open(path, "r") as f:
        c = f.read()
    if "{'j', 'a', 0x0411}" in c:
        return
    anchor = "{'r', 'u', 0x0419},  // Russian (Russia)\n"
    if anchor not in c:
        sys.exit(f"{path}: unexpected layout (missing Russian entry)")
    c = c.replace(
        anchor,
        anchor + "      {'j', 'a', 0x0411},  // Japanese (Japan)\n",
        1,
    )
    with open(path, "w") as f:
        f.write(c)


def patch_language_cpp(path: str) -> None:
    with open(path, "r") as f:
        c = f.read()
    if "bool JapaneseText()" in c:
        return

    has_korean = "KoreanPatchActive()" in c

    # 1. Insert Japanese() + EpisodeHasJapaneseGxt() right after Russian()
    russian_end = "    return russian;\n  }();\n  return on;\n}\n"
    if russian_end not in c:
        sys.exit(f"{path}: missing Russian() end anchor")
    korean_guard = "    if (KoreanPatchActive()) return false;\n" if has_korean else ""
    japanese_fn = (
        "\n"
        "bool Japanese() {\n"
        "  static const bool on = [] {\n"
        "    const uint16_t id = UserLangId();\n"
        "    if ((id & 0x3FF) != 0x11 && !OptionOn(\"GTAIV_JAPANESE\", false)) return false;\n"
        f"{korean_guard}"
        "    const char* missing = nullptr;\n"
        "    if (!HasFile(\"common\\\\text\\\\japanese.gxt\")) missing = \"common/text/japanese.gxt\";\n"
        "    else if (!HasFile(\"pc\\\\textures\\\\fonts_j.wtd\")) missing = \"pc/textures/fonts_j.wtd\";\n"
        "    else if (!HasFile(\"common\\\\data\\\\fonts_j.dat\")) missing = \"common/data/fonts_j.dat\";\n"
        "    if (missing) WarnF(\"gtaiv: Japanese: no %s in the game folder, the game stays in English\\n\", missing);\n"
        "    else WarnF(\"gtaiv: the game in Japanese\\n\");\n"
        "    return !missing;\n"
        "  }();\n"
        "  return on;\n"
        "}\n\n"
        "bool EpisodeHasJapaneseGxt() {\n"
        "  const uint32_t game = Rd32(kStartingEpisode);\n"
        "  if (game == 1) return HasFile(\"TLAD\\\\common\\\\text\\\\japanese.gxt\");\n"
        "  if (game == 2) return HasFile(\"TBoGT\\\\common\\\\text\\\\japanese.gxt\");\n"
        "  return true;\n"
        "}\n"
    )
    c = c.replace(russian_end, russian_end + japanese_fn, 1)

    # 2. Update LookupAnswer()
    lookup_old = (
        "uint32_t LookupAnswer() {\n"
        "  return Rd8(kJapaneseFlag) ? language::kJapanese : language::GameLanguageFor(UserLangId(), Russian());\n"
        "}"
    )
    lookup_new = (
        "uint32_t LookupAnswer() {\n"
        "  if (Japanese() || Rd8(kJapaneseFlag)) return language::kJapanese;\n"
        "  return language::GameLanguageFor(UserLangId(), Russian());\n"
        "}"
    )
    if lookup_old not in c:
        sys.exit(f"{path}: missing LookupAnswer() anchor")
    c = c.replace(lookup_old, lookup_new, 1)

    # 3. Generalize missing-text cache for both Russian and Japanese
    missing_old = (
        "Missing g_missing[3];\n\n"
        "std::vector<uint8_t> ReadAll(const std::string& rel) {\n"
        "  std::ifstream in(HostPath(Game().guest_dir + \"\\\\\" + rel), std::ios::binary);\n"
        "  return std::vector<uint8_t>((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());\n"
        "}\n\n"
        "void ReadMissing(uint32_t game, Missing& m) {\n"
        "  m.read = true;\n"
        "  const std::string dir = std::string(game == 1 ? \"TLAD\\\\\" : game == 2 ? \"TBoGT\\\\\" : \"\") + \"common\\\\text\\\\\";\n"
        "  const std::vector<uint8_t> american = ReadAll(dir + \"american.gxt\"), russian = ReadAll(dir + \"russian.gxt\");\n"
        "  language::GxtTables am, ru;\n"
        "  if (!language::ReadGxt(american.data(), american.size(), &am) ||\n"
        "      !language::ReadGxt(russian.data(), russian.size(), &ru)) {\n"
        "    WarnF(\"gtaiv: Russian: %samerican.gxt or russian.gxt unreadable, no English for missing texts\\n\", dir.c_str());\n"
        "    return;\n"
        "  }\n"
        "  for (const auto& [hash, text] : language::MissingTexts(american.data(), american.size(), am, ru)) {\n"
        "    std::u16string s = text;\n"
        "    s += u'\\0';\n"
        "    if (const uint32_t va = GuestCopy(s.data(), s.size() * sizeof(char16_t))) m.texts[hash] = va;\n"
        "  }\n"
        "  WarnF(\"gtaiv: Russian: %zu texts from %samerican.gxt that russian.gxt lacks\\n\", m.texts.size(), dir.c_str());\n"
        "}\n\n"
        "}  // namespace\n\n"
        "// The English text for a key the game did not find in Russian (the game\n"
        "// being played's own, then IV's), or 0.\n"
        "uint32_t RussianMissingText(uint32_t hash) {\n"
        "  if (!Russian()) return 0;\n"
        "  const uint32_t game = Rd32(kStartingEpisode);\n"
        "  std::lock_guard<std::mutex> l(g_missing_mu);\n"
        "  for (const uint32_t g : {game, 0u}) {\n"
        "    if (g > 2) continue;\n"
        "    Missing& m = g_missing[g];\n"
        "    if (!m.read) ReadMissing(g, m);\n"
        "    if (auto it = m.texts.find(hash); it != m.texts.end()) return it->second;\n"
        "  }\n"
        "  return 0;\n"
        "}\n\n"
        "bool RussianText() { return Russian(); }"
    )
    missing_new = (
        "Missing g_missing[3], g_missing_jp[3];\n\n"
        "std::vector<uint8_t> ReadAll(const std::string& rel) {\n"
        "  std::ifstream in(HostPath(Game().guest_dir + \"\\\\\" + rel), std::ios::binary);\n"
        "  return std::vector<uint8_t>((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());\n"
        "}\n\n"
        "void ReadMissing(uint32_t game, Missing& m, const char* file, const char* label) {\n"
        "  m.read = true;\n"
        "  const std::string dir = std::string(game == 1 ? \"TLAD\\\\\" : game == 2 ? \"TBoGT\\\\\" : \"\") + \"common\\\\text\\\\\";\n"
        "  if (!HasFile(dir + file)) return;\n"
        "  const std::vector<uint8_t> american = ReadAll(dir + \"american.gxt\"), localized = ReadAll(dir + file);\n"
        "  language::GxtTables am, loc;\n"
        "  if (!language::ReadGxt(american.data(), american.size(), &am) ||\n"
        "      !language::ReadGxt(localized.data(), localized.size(), &loc)) {\n"
        "    WarnF(\"gtaiv: %s: %samerican.gxt or %s unreadable, no English for missing texts\\n\", label, dir.c_str(), file);\n"
        "    return;\n"
        "  }\n"
        "  for (const auto& [hash, text] : language::MissingTexts(american.data(), american.size(), am, loc)) {\n"
        "    std::u16string s = text;\n"
        "    s += u'\\0';\n"
        "    if (const uint32_t va = GuestCopy(s.data(), s.size() * sizeof(char16_t))) m.texts[hash] = va;\n"
        "  }\n"
        "  WarnF(\"gtaiv: %s: %zu texts from %samerican.gxt that %s lacks\\n\", label, m.texts.size(), dir.c_str(), file);\n"
        "}\n\n"
        "uint32_t LookupMissingText(uint32_t hash, Missing (&cache)[3], const char* file, const char* label) {\n"
        "  const uint32_t game = Rd32(kStartingEpisode);\n"
        "  std::lock_guard<std::mutex> l(g_missing_mu);\n"
        "  for (const uint32_t g : {game, 0u}) {\n"
        "    if (g > 2) continue;\n"
        "    Missing& m = cache[g];\n"
        "    if (!m.read) ReadMissing(g, m, file, label);\n"
        "    if (auto it = m.texts.find(hash); it != m.texts.end()) return it->second;\n"
        "  }\n"
        "  return 0;\n"
        "}\n\n"
        "}  // namespace\n\n"
        "// The English text for a key the game did not find in Russian (the game\n"
        "// being played's own, then IV's), or 0.\n"
        "uint32_t RussianMissingText(uint32_t hash) {\n"
        "  return Russian() ? LookupMissingText(hash, g_missing, \"russian.gxt\", \"Russian\") : 0;\n"
        "}\n\n"
        "uint32_t JapaneseMissingText(uint32_t hash) {\n"
        "  if (!Japanese() || !EpisodeHasJapaneseGxt()) return 0;\n"
        "  return LookupMissingText(hash, g_missing_jp, \"japanese.gxt\", \"Japanese\");\n"
        "}\n\n"
        "bool RussianText() { return Russian(); }\n"
        "bool JapaneseText() { return Japanese(); }"
    )
    if missing_old not in c:
        sys.exit(f"{path}: missing ReadMissing()/RussianMissingText() anchor")
    c = c.replace(missing_old, missing_new, 1)

    # 4. f_007BEF90
    lookup_fn_old = (
        "void f_007BEF90(Ctx& c) {\n"
        "  if (!Russian()) return f_007BEF90_lifted(c);\n"
        "  c.eax = RussianAnswer();\n"
        "  c.esp += 4;  // ret\n"
        "}"
    )
    lookup_fn_new = (
        "void f_007BEF90(Ctx& c) {\n"
        "  if (Russian()) {\n"
        "    c.eax = RussianAnswer();\n"
        "    c.esp += 4;  // ret\n"
        "    return;\n"
        "  }\n"
        "  if (Japanese()) {\n"
        "    Wr8(kJapaneseFlag, 1);\n"
        "    c.eax = language::kJapanese;\n"
        "    c.esp += 4;  // ret\n"
        "    return;\n"
        "  }\n"
        "  f_007BEF90_lifted(c);\n"
        "}"
    )
    if lookup_fn_old not in c:
        sys.exit(f"{path}: missing f_007BEF90 anchor")
    c = c.replace(lookup_fn_old, lookup_fn_new, 1)

    # 5. f_008A3880 (handle both Korean-patched and stock kits)
    gxt_marker = "  f_008A3880_lifted(c);\n"
    if gxt_marker not in c:
        sys.exit(f"{path}: missing f_008A3880 marker")
    gxt_japanese = (
        "  f_008A3880_lifted(c);\n"
        "  if (Japanese()) {\n"
        "    const uint32_t lang = ask ? LookupAnswer() : Rd32(kLanguage);\n"
        "    if (lang != language::kJapanese) return;\n"
        "    if (!EpisodeHasJapaneseGxt()) {\n"
        "      Wr8(self + kTextRegion, 'e');\n"
        "      Wr8(self + kTextJapanese, 0);\n"
        "      return;\n"
        "    }\n"
        "    static const uint32_t name = [] {\n"
        "      static const char kName[] = \"JAPANESE.GXT\";\n"
        "      return GuestCopy(kName, sizeof kName);\n"
        "    }();\n"
        "    if (!name) return;\n"
        "    Wr8(self + kTextRegion, 'j');\n"
        "    Wr8(self + kTextJapanese, 1);\n"
        "    c.eax = name;\n"
        "    return;\n"
        "  }\n"
    )
    c = c.replace(gxt_marker, gxt_japanese, 1)

    # 6. hook_008A3E02 (text object constructor)
    ctor_korean = (
        "void hook_008A3E02(Ctx& c) {\n"
        "  Wr8(c.esi + kTextRegion, Russian() ? 'r' : KoreanPatchActive() ? 'j' : 'e');\n"
        "}"
    )
    ctor_stock = "void hook_008A3E02(Ctx& c) { Wr8(c.esi + kTextRegion, Russian() ? 'r' : 'e'); }"
    jp_ctor_prefix = (
        "void hook_008A3E02(Ctx& c) {\n"
        "  if (Japanese()) {\n"
        "    Wr8(c.esi + kTextRegion, 'j');\n"
        "    Wr8(c.esi + kTextJapanese, 1);\n"
        "    Wr8(kJapaneseFlag, 1);\n"
        "    return;\n"
        "  }\n"
    )
    if ctor_korean in c:
        c = c.replace(
            ctor_korean,
            jp_ctor_prefix + "  Wr8(c.esi + kTextRegion, Russian() ? 'r' : KoreanPatchActive() ? 'j' : 'e');\n}",
            1,
        )
    elif ctor_stock in c:
        c = c.replace(
            ctor_stock,
            jp_ctor_prefix + "  Wr8(c.esi + kTextRegion, Russian() ? 'r' : 'e');\n}",
            1,
        )
    else:
        sys.exit(f"{path}: missing hook_008A3E02 anchor")

    # 7. Ensure kJapaneseFlag is set before SETTINGS.CFG / profile language checks
    cfg_old = (
        "void hook_007C72E7(Ctx& c) {\n"
        "  const uint32_t stored = Rd32(kLanguage), lookup = LookupAnswer();\n"
        "  const uint32_t lang =\n"
        "      language::StartLanguage(Rd32(kLookupLanguage), stored, lookup, Russian(), Rd8(kJapaneseFlag) != 0);"
    )
    cfg_new = (
        "void hook_007C72E7(Ctx& c) {\n"
        "  if (Japanese()) Wr8(kJapaneseFlag, 1);\n"
        "  const uint32_t stored = Rd32(kLanguage), lookup = LookupAnswer();\n"
        "  const uint32_t lang =\n"
        "      language::StartLanguage(Rd32(kLookupLanguage), stored, lookup, Russian(), Rd8(kJapaneseFlag) != 0);"
    )
    if cfg_old not in c:
        sys.exit(f"{path}: missing hook_007C72E7 anchor")
    c = c.replace(cfg_old, cfg_new, 1)

    prof_old = (
        "void hook_007C9685(Ctx& c) {\n"
        "  Wr32(kLanguage, language::StoredLanguage(c.eax, LookupAnswer(), Russian(), Rd8(kJapaneseFlag) != 0));\n"
        "}"
    )
    prof_new = (
        "void hook_007C9685(Ctx& c) {\n"
        "  if (Japanese()) Wr8(kJapaneseFlag, 1);\n"
        "  Wr32(kLanguage, language::StoredLanguage(c.eax, LookupAnswer(), Russian(), Rd8(kJapaneseFlag) != 0));\n"
        "}"
    )
    if prof_old not in c:
        sys.exit(f"{path}: missing hook_007C9685 anchor")
    c = c.replace(prof_old, prof_new, 1)

    with open(path, "w") as f:
        f.write(c)


def patch_update_folder_cpp(path: str) -> None:
    with open(path, "r") as f:
        c = f.read()
    if "JapaneseMissingText" in c:
        return

    decl_old = "bool RussianText();\nuint32_t RussianMissingText(uint32_t hash);\n"
    decl_new = (
        "bool RussianText();\n"
        "bool JapaneseText();\n"
        "uint32_t RussianMissingText(uint32_t hash);\n"
        "uint32_t JapaneseMissingText(uint32_t hash);\n"
    )
    if decl_old not in c:
        sys.exit(f"{path}: missing RussianMissingText declarations")
    c = c.replace(decl_old, decl_new, 1)

    get_old = (
        "  if (c.eax == 0x011FB440)\n"
        "    if (const uint32_t s = RussianMissingText(hash)) c.eax = s;\n"
    )
    get_new = (
        "  if (c.eax == 0x011FB440) {\n"
        "    if (const uint32_t s = RussianMissingText(hash)) c.eax = s;\n"
        "    else if (const uint32_t s = JapaneseMissingText(hash)) c.eax = s;\n"
        "  }\n"
    )
    if get_old not in c:
        sys.exit(f"{path}: missing f_008A3BF0 anchor")
    c = c.replace(get_old, get_new, 1)

    exists_old = (
        "  const bool russian = RussianText();\n"
        "  if (key && (FfData() || russian)) {\n"
        "    const uint32_t hash = uint32_t(CallGuest(c, 0x0045CF50, {key, 0}));\n"
        "    if (FfData() && FindText(hash)) {\n"
        "      c.eax = 1;\n"
        "      c.esp += 8;  // ret 4\n"
        "      return;\n"
        "    }\n"
        "    c.ecx = self;\n"
        "    if (russian) {\n"
        "      f_008A3CF0_lifted(c);\n"
        "      if (!(c.eax & 0xFF) && RussianMissingText(hash)) c.eax = (c.eax & ~0xFFu) | 1;\n"
        "      return;\n"
        "    }\n"
        "  }"
    )
    exists_new = (
        "  const bool russian = RussianText(), japanese = JapaneseText();\n"
        "  if (key && (FfData() || russian || japanese)) {\n"
        "    const uint32_t hash = uint32_t(CallGuest(c, 0x0045CF50, {key, 0}));\n"
        "    if (FfData() && FindText(hash)) {\n"
        "      c.eax = 1;\n"
        "      c.esp += 8;  // ret 4\n"
        "      return;\n"
        "    }\n"
        "    c.ecx = self;\n"
        "    if (russian || japanese) {\n"
        "      f_008A3CF0_lifted(c);\n"
        "      if (!(c.eax & 0xFF) && (RussianMissingText(hash) || JapaneseMissingText(hash)))\n"
        "        c.eax = (c.eax & ~0xFFu) | 1;\n"
        "      return;\n"
        "    }\n"
        "  }"
    )
    if exists_old not in c:
        sys.exit(f"{path}: missing f_008A3CF0 anchor")
    c = c.replace(exists_old, exists_new, 1)

    with open(path, "w") as f:
        f.write(c)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", required=True, help="Path to Liberty Pro Max kit directory")
    args = ap.parse_args()

    src_dir = os.path.join(args.kit, "src")
    patch_language_h(os.path.join(src_dir, "language.h"))
    patch_language_cpp(os.path.join(src_dir, "language.cpp"))
    patch_update_folder_cpp(os.path.join(src_dir, "update_folder.cpp"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
