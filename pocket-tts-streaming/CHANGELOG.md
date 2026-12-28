# Changelog

## 1.3.3

- More fluent speech: the first sentence is only cut at a punctuation mark or after 20 words, no longer after 7 words. The new option `s2s_force_first_fragment_after_words` changes this number.

## 1.3.2

- Markdown in answers of language models (bold, lists, headings, links, code, tables) is removed before speaking. Characters such as `**` were spoken as made-up words.

## 1.3.1

- Fixed: the add-on never announced itself to Home Assistant, so the Wyoming integration was not discovered and the add-on could not be selected as text-to-speech. After the update, open **Settings > Devices & services** and confirm the discovered Wyoming integration.

## 1.3.0

- Built-in voices are downloaded when they are used for the first time, no longer all at startup. This makes the start faster and saves memory.
- The web page is available during startup and shows what is being loaded. It also shows which voices are not downloaded yet.
- Fixed: models were stored inside the container and downloaded again whenever it was recreated. They are now kept in `/share/pocket_tts_streaming/models`.

## 1.2.1

- Workaround for German: numbers, dates, times, prices and measured values are spelled out before they are spoken, because the German Pocket TTS model does not pronounce digits intelligibly.
- The web page suggests a text for recording a voice, in the active language.

## 1.2.0

- New web page ("Open Web UI") to listen to every voice, and to upload, clone and delete your own voices.
- New `custom_voices` option: a list of names and audio files, looked up in `/share/pocket_tts_streaming/voices` and `/media`. Most audio formats work, the original file is not changed, and a changed file is cloned again on the next start.
- The add-on now has read access to `/media`.
- Added this changelog.

## 1.1.0

- New `language` option for all Pocket TTS languages: English, German, French, Spanish, Italian, Portuguese and Dutch.
- All 27 built-in voices can be selected and work with every language.
- New `custom_voice` option to use a cloned voice as default.
- Cloned voices are stored per language and are cloned again after a language change.
- **Breaking:** `voice` only accepts built-in voices. Move the name of a cloned voice to `custom_voice`.

## 1.0.1

- New `volume_gain` option.
