# Subsystem: UI Languages / Localization

**Count: 36 menu entries = 35 distinct languages**, with Portuguese offered as two
rows — Português (BR) and Português (PT). (Verified by enumerating the autonym table
against the resource image, Nov 2026. An earlier pass undercounted at 34 by probing a
guessed name-list; the misses were Bulgarian and Serbian — always enumerate, don't probe.)

Source: resource system `fRSC_SetLanguage`/`fRSC_LoadLanguageResource`,
`fUIFrame_GetSystemLanguage`/`CheckSystemLanguage`/`IsRtlLanguage`; language setting =
camera value **0xbe0** (`fINF_ChangeCameraValue(0xbe0)`). Autonym strings are UTF-16LE
in the RESOURCE_A volume (menu-name table around file offset 0xd80d00 in
analysis/p600_decrypted.bin). Menu title "…/Language" is localized per language.

## The 35 languages
Latin-script (share the base Latin font):
Čeština, Dansk, Deutsch, English, Español, Français, Bahasa Indonesia, Italiano,
Magyar, Nederlands, Norsk, Polski, **Português (BR)**, **Português (PT)**, Română,
Srpski, Suomi, Svenska, Tiếng Việt, Türkçe
Own-script (each ships a dedicated glyph font, see below):
Български, Ελληνικά, Русский, Українська, عربي (Arabic), فارسی (Persian),
हिन्दी (Hindi), मराठी (Marathi), বাংলা (Bengali), தமிழ் (Tamil), తెలుగు (Telugu),
ภาษาไทย (Thai), 简体中文, 繁體中文, 日本語, 한글

## Font/glyph mechanism ("Higlyph")
Non-Latin scripts load a dedicated glyph file `A:\<Script>.hhf` via `fRSC_InitHiglyph`:
English, Arabic, ChineseSimp, ChineseTrad, Japanese, Hangul, Thai, Hindi, Bengal,
Tamil, Telugu (+ "2" variants). A language can only be offered if its script has a
font here.

## Sinhala: NOT supported
No `සිංහල`/`Sinhala` string anywhere, AND no `Sinhala.hhf` glyph font — so the camera
cannot render Sinhala even though it ships Tamil/Hindi/Bengali/Telugu/Thai fonts.

## Verify / re-enumerate
`grep` the autonym table or run a UTF-16LE enumeration over
analysis/p600_decrypted.bin around 0xd80d00. For absolute certainty, walk the language
menu item/pointer array referenced by `fUIFrame_DrawMenuLanguageItemText`
(value 0xbe0). Grep symbols.json for `Language`/`RSC`/`Higlyph`.
