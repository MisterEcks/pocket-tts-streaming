# Changelog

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
