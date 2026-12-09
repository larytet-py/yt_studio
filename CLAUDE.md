# Video Script Guidelines

## Two-file convention: script.md vs SRT

There are two representations of the narration:

- **script.md** — source of truth, feeds the TTS voice. Use **full spoken words** throughout: spell out all numbers, prices, dates, and strikes.
- **SRT subtitle file** — generated from script.md and uploaded to YouTube. Use **compact numeric notation** in the SRT: digits, decimal prices, and short date forms.

When editing script.md, always write the spoken form. The SRT is generated automatically and uses the compact form.

## Text-to-Speech formatting (script.md)

TTS reads text literally. Follow these rules when writing or reviewing scripts:

**Numbers and prices** - never use digits with decimals or fractions; spell them out:
- `1.50` → `one fifty`
- `14.50` → `fourteen fifty`
- `2.50` → `two fifty`
- `0.25` → `twenty five cents`

**Dates** - spell out month and day:
- `Sep 18` → `September eighteenth`
- `Sep 4` → `September fourth`

**Option strikes and prices** - spell out:
- `17.50` → `seventeen fifty`
- `100` strike → `one hundred`

**Option spreads** - never use slash notation; TTS says "slash" out loud:
- `295/300` → `295 300`
- `300/305` → `300 305` or `three hundred three hundred five`

**Strikes and prices in general** - prefer words when it sounds more natural in speech.

## SRT subtitle formatting

In the generated SRT file, use compact numeric notation so subtitles are easy to read on screen:
- Dates: `Sep 18`, `Sep 4`
- Prices and strikes: `17.50`, `100`, `2.10`
- Spreads: `295/300`

To specify different text for subtitle vs voice in script.md, put the subtitle text first, then append the voice-over in a `*[Voice over ...]*` annotation:

```
> I'm short 4 puts at the 17.50 strike. *[Voice over I'm short four puts at the seventeen fifty strike.]*
```

The subtitle text (compact notation) comes first. The spoken TTS text goes inside `*[Voice over ...]*`. Lines without `*[Voice over ...]*` use the same text for both.

## Title and description suggestions

Every time the user asks to generate or review a video, suggest 3 title options and a ready-to-paste description. Do this before or after image checklist - not as a separate step.

**Title:** follow the formula in `template.md` - `[Hook] | [Tickers] | Week of [Month Day]`. Pick a hook that captures the dominant theme: a key level being tested, a narrative (fading volatility, assignment risk), or an expected outcome. Offer 3 options ranging from neutral to punchy.

Good title example: "Betting on Gold to Stay Put! | GDX IWM VXX TLT | Week of Sep 4" - specific to the trade, states the thesis, has personality. Aim for this register.

**Description:** follow the formula in `template.md`. Build it from the script:
- List every active ticker with a 3-5 word position summary in parentheses
- Add the "Friday expirations" line only if something expires that Friday
- Keep it under 5 lines total

## Timestamps

When a script contains a Jerusalem time (e.g. `19:25:42 Jerusalem`), convert it to EDT (subtract 7 hours) and replace the timestamp in the script text. Example: `19:25:42 Jerusalem` → `12:25:42 EDT`.

## Pre-generation checklist

Before running the video generator, confirm these image files exist next to `script.md`:

| File | Required when |
|---|---|
| `positions.png` | script mentions positions screenshot |
| `trades.png` | script mentions 7-day trades screenshot |
| `GDX_daily.png` | script has GDX section |
| `IWM_daily.png` | script has IWM section |
| `VXX_daily.png` | script has VXX section |
| `TLT_daily.png` | script has TLT section |

If any referenced image is missing or the hint is ambiguous, prompt the user before generating.
