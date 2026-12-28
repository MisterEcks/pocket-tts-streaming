# Pocket TTS Streaming for Home Assistant

An ultra-low latency, fully local Text-to-Speech (TTS) engine for Home Assistant, powered by the Wyoming protocol and Kyutai's Pocket TTS model. 

This Add-on doesn't just read text—it allows your Home Assistant LLM to dynamically change voices, express emotions, and switch characters mid-sentence using simple text tags, all while running entirely on your local hardware.

## ✨ Key Features
* **Blazing Fast Streaming:** Uses `stream2sentence` to chunk text and streams audio chunks directly to your smart speakers before the sentence even finishes generating.
* **Dynamic Emotion & Character Switching:** Teach your LLM to use tags like `[happy]`, `[sad]`, or `[sarcastic]`. The engine silently strips the tag and instantly hot-swaps the voice mathematical weights in a fraction of a millisecond.
* **Instant Voice Cloning (Requires HF Token):** Drop any 5-10 second `.wav` file into the `/share` folder. The Add-on automatically normalizes the audio, clones the voice, and saves the highly-efficient `.safetensors` state locally.
* **Phonetic Pronunciation Dictionary:** Automatically correct words your TTS struggles with (like local street names or smart home brands) using a simple, hot-reloadable JSON file.

---

## 🔑 Optional: Hugging Face Token (For Voice Cloning)

This Add-on works out-of-the-box with 27 built-in voices in 7 languages and requires **no authentication** for standard TTS generation. 

However, if you want to use the **Voice Cloning** feature, you will need to provide a free Hugging Face API token. This is because the specific model weights required to analyze and clone custom `.wav` files are gated by Hugging Face and require an authenticated download on first use.

**How to get your token (if you want custom voices):**
1. Go to [Hugging Face](https://huggingface.co/) and create a free account.
2. Click your profile picture in the top right and go to **Settings > Access Tokens**.
3. Click **Create new token** (a standard "Read" token is all you need).
4. Open [kyutai/pocket-tts](https://huggingface.co/kyutai/pocket-tts) while logged in and accept the terms of use. Without this step the download is refused, even with a token.
5. Copy the token and paste it into the `hf_token` field in the Add-on's Configuration tab.

---

## 💻 Hardware Requirements

This Add-on is optimized for x86_64 and aarch64 systems. 

* **Recommended:** Intel i5 / N100 or equivalent. On an i5, inference is nearly instantaneous.
* **Raspberry Pi:** While it will run on a Raspberry Pi 4/5, please note that PyTorch inference is CPU-intensive. You may experience higher latency or stuttering on lower-powered ARM SBCs compared to a dedicated mini-PC.
  
---

## 🛠️ Installation

1. Navigate to **Settings > Add-ons > Add-on Store** in Home Assistant.
2. Click the three dots (top right) and select **Repositories**.
3. Add the URL of your GitHub repository.
4. Close the modal, refresh the page, and search for **Pocket TTS Streaming**.
5. Click **Install**.
6. *(Optional)* Paste your Hugging Face token into the Configuration tab if you plan to clone voices.
7. Ensure **Start on boot** is enabled, and click **Start**.

Once started, the Add-on announces itself to Home Assistant. To use it as a voice:

1. Go to **Settings > Devices & services** and confirm the discovered **Wyoming Protocol** integration for Pocket TTS Streaming.
2. Go to **Settings > Voice assistants**, open your assistant and select **Pocket TTS Streaming** under **Text-to-speech**, then a language and voice.

**It cannot be selected?**
* It is missing from the list: the integration is not set up. If it was not discovered, click **Add integration > Wyoming Protocol** and enter the host name shown on the Add-on page (or the IP address of Home Assistant) and port `10222`.
* It is greyed out: the language of the assistant does not match the `language` of the Add-on. After changing `language`, reload the Wyoming integration.

---

## ⚙️ Configuration Options

You can tune the engine directly from the Add-on's "Configuration" tab:

* **`hf_token`**: (Optional) Your Hugging Face API token, required *only* if you are dropping custom `.wav` files into the share folder for cloning.
* **`language`**: The language model to load (default: `english_2026-01`). Choose `english`, `german`, `french`, `spanish`, `italian`, `portuguese` or `dutch`. The `_24l` variants are larger, slower preview models, and the dated `english_*` entries are specific model versions. One language is active at a time; its model is downloaded on the first start.
* **`voice`**: The default built-in voice (default: `alba`). Every voice works with every language, e.g. `german` with `anna`.
* **`custom_voice`**: (Optional) The name of your own cloned voice, e.g. `glados`. Overrides `voice` when set.
* **`custom_voices`**: (Optional) A list of voices to clone from audio files, see [below](#how-to-clone-a-new-voice-or-emotion-hf-token-required).
* **`s2s_force_first_fragment_after_words`**: (Default: 20) Speech starts at the first punctuation mark. If none arrives, it starts after this many words, even in the middle of a sentence. Lower values start earlier, higher values sound more fluent.
* **`enable_phonetic_dict`**: Toggles the custom pronunciation dictionary on or off.
* **`pytorch_threads`**: (Default: 4) The number of CPU threads PyTorch is allowed to use. 
* **`speaker_tail_padding`**: (Default: 0.3) Adds a fraction of a second of pure silence to the end of the audio stream.

---

## 🗣️ Voices & Instant Cloning

The Add-on comes with 27 built-in voices. Each one is downloaded when it is used for the first time (4 to 8 MB, more for a `_24l` model), which delays that first sentence a little and needs an internet connection. Use **Listen** on the web page to download a voice in advance. Downloads are kept in `/share/pocket_tts_streaming/models`:
`alba`, `anna`, `azelma`, `bill_boerst`, `caro_davy`, `charles`, `cosette`, `daan`, `eponine`, `estelle`, `eve`, `fantine`, `george`, `giovanni`, `jane`, `javert`, `jean`, `juergen`, `lola`, `marius`, `mary`, `michael`, `paul`, `peter_yearsley`, `rafael`, `stuart_bell`, `vera`.

Voices recorded by native speakers: `juergen` (German), `estelle` (French), `lola` (Spanish), `giovanni` (Italian), `rafael` (Portuguese), `daan` (Dutch). The others are English speakers and may have an accent in other languages.

**Updating from 1.0.x:** `voice` is now a drop-down of the built-in voices. If you had entered a cloned voice there, move its name to `custom_voice`.

### How to Clone a New Voice or Emotion (HF Token Required)
A cloned voice speaks the language selected in `language`. Record 5 to 30 seconds of clear speech, ideally in that language. **Only clone a voice with that person's explicit consent**, as the model's terms require. There are three ways:

**1. Web page (easiest).** Click **Open Web UI** on the Add-on page. There you can listen to every voice with your own text, upload a recording in most audio formats, and delete your own voices. The page also suggests a text for the recording in the active language.

**2. Configuration.** Upload the file under **Media > My media** or copy it to `/share/pocket_tts_streaming/voices/`, then add it to the configuration and restart the Add-on:

```yaml
custom_voices:
  - name: grandma
    file: grandma.m4a
  - name: alba_happy
    file: recordings/happy.mp3
```

`file` is looked up in `/share/pocket_tts_streaming/voices/` first, then in `/media`. The original file is not changed. If you replace it, the voice is cloned again on the next start. Removing the entry removes the voice.

**3. Folder.** Drop a file into your Home Assistant `/share` drive:

1. Record a clear, 5 to 10-second voice sample of someone speaking.
2. Ensure it is a standard **16-bit PCM `.wav`** file.
3. Drop the file into `\\<YOUR_HA_IP>\share\pocket_tts_streaming\voices\`.
4. The Add-on will instantly detect the file, mathematically level the volume, extract the `.safetensors` voice state, and make it available for use instantly.

New voices are available as `[name]` tags right away. If one is missing from the voice list in Home Assistant, reload the Wyoming integration.

**Note on Local Storage:** The Add-on automatically saves the generated `.safetensors` file right next to your `.wav` file. A voice state only works with the language model that created it, so for every language other than `english_2026-01` it is stored in a subfolder such as `voices/german/`. After a language change, your existing `.wav.done` files are cloned again for the new language on startup (HF token required). This means the model weights are permanently cached locally on your machine—it never has to re-clone the voice upon reboot!

### File Naming Convention
* **Base Voices:** Name the file `glados.wav` or `jarvis.wav`. You can now use `[glados]` or `[jarvis]` in your text.
* **Emotions:** If your default voice is `alba`, and you want her to sound happy, name the file `alba_happy.wav`. When the text contains `[happy]`, it will automatically switch to this state.

---

## 🧠 Setting up the LLM Prompt (The Magic)

To actually use the dynamic emotion system, you must instruct your Home Assistant LLM (OpenAI, LocalAI, Ollama, etc.) on how and when to use the bracket tags. 

Go to **Settings > Voice Assistants**, open your configured Assistant, and paste this exact block into the **System Prompt** instructions:

```text
You are the smart home assistant for this house. Keep your answers brief, conversational, and helpful. 

You have the ability to express emotion and change your vocal tone by placing a tag in brackets. For every sentence you speak, determine the context and apply the appropriate emotion tag.

CRITICAL RULES FOR TAGGING:
1. You MUST place the tag at the very beginning of the sentence. Never put a tag in the middle or at the end.
2. CONTEXTUAL OVERRIDE: If it is late at night (past 10 PM), do NOT return to [normal]. Stay in [whisper] for the entire response to avoid waking others.
3. If an emotion is finished and it is daytime, you MUST start the next sentence with [normal] to reset the voice.

AVAILABLE TAGS:
* [normal] - Standard, helpful responses. Use this to reset after an emotion during the day.
* [happy] - Good news, cheerful greetings, or successful tasks.
* [sad] - Bad news, errors, or expressing sympathy.
* [angry] - Repeated errors or unauthorized access.
* [whisper] - Use if it is late at night, if the user is sleeping, or for secrets.
* [sarcastic] - For ridiculous questions or humorous observations.

COMPLEX EXAMPLES:

User: "It's 2 AM, is the front door locked?"
Assistant: "[whisper] Yes, the front door is locked. [whisper] Everyone is safe and sound. [whisper] I've also dimmed the hallway lights for you."

User: "Set the house temperature to 40 degrees." (Daytime)
Assistant: "[sarcastic] Oh, great idea. I'll just turn the living room into a walk-in freezer. [normal] I've set the thermostat to 68 degrees instead to save us all from hypothermia."

User: "I'm home! Did I miss anything?" (Daytime)
Assistant: "[happy] Welcome back! [normal] The vacuum finished cleaning the hallway, [sad] but I should mention the back gate was left open for two hours earlier. [normal] It is closed now."
```

*(Note: The Python script will look for corresponding `.wav` files for these tags. For example, if your base voice is `alba`, you must record and drop `alba_happy.wav`, `alba_sad.wav`, `alba_angry.wav`, etc., into your `voices/` folder for the emotional shifts to work!)*

---

## 🧹 Markdown

Language models often answer in Markdown. The Add-on removes it before speaking: `**8867 Watt**` becomes "8867 Watt", and of a link only its text is spoken. Voice tags such as `[happy]` are kept.

---

## 🔢 German Numbers (Workaround)

The German Pocket TTS model does not pronounce digits intelligibly. With `language` set to `german`, the Add-on therefore spells out numbers first: "21.5 °C" becomes "einundzwanzig Komma fünf Grad". Other languages are not affected. The code is isolated in `workaround_german_numbers.py`, so it can be removed once Pocket TTS handles this itself. As it runs before the phonetic dictionary, dictionary entries containing digits have no effect in German.

---

## 📖 The Phonetic Dictionary

AI TTS models often struggle with local street names, unique family names, or tech acronyms. 

If you enable the Phonetic Dictionary in the Add-on config, a file named `pronunciations.json` will be generated at `\share\pocket_tts_streaming\pronunciations.json`.

Open it in any text editor to force the TTS engine to read things correctly.

**Example `pronunciations.json`:**
```json
{
  "HAOS": "Home Assistant O S",
  "WLED": "W L E D",
  "Siobhan": "Shiv-awn",
  "Aqara": "Ah-car-uh",
  "Wyze": "Wise"
}
```
*Note: The dictionary is case-insensitive, so mapping "Wyze" to "Wise" will also fix "wyze" and "WYZE". Hyphens are helpful for forcing the correct syllable emphasis!*
