# Slidesong user guide

Slidesong turns a song and your Immich photos into a video whose photos follow the lyrics. You give it the song
and say whose photos and from when; it proposes a photo for every shot; you review and adjust; it makes the video.

*Versión en español: [user-guide.es.md](user-guide.es.md).*

## Home
- **New video**: give it a title and choose its kind, *Photos from Immich* or *My own images* (see
  [With your own images](#with-your-own-images)); it can't be changed later. Next come the song and the photos.
- Each card shows the project's step and what to do next («Upload the MP3», «Suggest photos», «Review the
  storyboard», «Watch the video»…). Versions of a project appear right after it.
- **The GPU computer** (top right), if there is one: *ready*, *busy* (new work waits until it is done) or *off*
  (jobs run on the server, more slowly).
- **Learning**: what the app has learned from your corrections (see [Learning](#learning)).
- **Backup**: download a copy of everything (see [Backups](#backups)).
- The language (English / Español) is chosen at the top.

A project has four steps, in the tabs at the top: **① Song → ② Photos → ③ Storyboard → ④ Video**. You can go back
and forth; the app opens each project where it makes sense.

## ① Song
1. **Upload MP3** (WAV, M4A, OGG and FLAC work too).
2. Paste the **lyrics**, one line per row. Suno tags such as `[Chorus]` or `[Bridge – Intimate]` mark the parts of
   the song: the app uses them for the pace and the transitions. In round brackets, only the name of a part is a tag,
   like `(Chorus)` or `(Verse 2)`, also with how it is performed, like `(Chorus, softly)`; any other line, like
   `(oh, oh, oh)` or `(Hook, line and sinker)`, is sung. Repeat marks on a line of their own, like `(x2)` or `(repeat)`,
   are left out. If a tag is taken for sung, write it in square brackets.
3. **Sung in**: the song's language, detected from the lyrics; change it if it is wrong.
4. **Analyze the song**: it finds the beat and the moment of each line (a couple of minutes), and splits the song
   into shots.

Then **Synced** shows each line with its moment, how it is read (an English translation and what a photo
illustrating it would show) and which shots it falls on. The subtitle icon next to a line puts that line on the
video (with «Subtitles: Chosen» in ② Photos). If you change the lyrics or the MP3, analyze again: the photos you had
chosen move to the new shots at the same moments.

A time marked **≈** was not clearly heard in the song: it is an estimate. If half or more are, the lyrics could
not be synced: check that they are what is sung, and the language, and analyze again.

## ② Photos
Which photos the app can use, and how it tells the story. Then **Suggest photos**.

- **Who's in them**: the people (from Immich) in the video. With none chosen, every photo from those dates counts.
- **When**: the dates (shortcuts: this summer, last 6 months, all of a year).
- **Theme** (optional): photos that match it come first (*beach, Christmas, birthday…*).
- **Avoid** (optional): photos that look like this drop way down (*beach, pool…*).
- **Immich album** (optional): its photos get priority. Handy to hand-pick a tray of photos in Immich first.
- **Sensitive photos** (shirtless, swimwear, diaper, bath…, from the photo tags): *suggest with a warning*, *avoid
  them* (only when nothing better fits) or *never suggest them*.
- **Pace**: *slow* (short lines share a photo), *normal* (about one photo per line), *fast* (two per line).
- **Photo order**: *by date, flexible* (a photo may move a few days to fit a line better; *Date margin* sets how many,
  or *Other…* for your own number), *strict* or *free*.
- **Camera movement**: *calm*, *normal* or *lively*.
- **Videos**: none, some (about 8 % of the shots, 15 % at most) or plenty (about 20 %, 35 % at most): short clips of
  your Immich videos, without sound. The app puts them first in choruses and loud parts, never two in a row nor in the
  first or last shot (the ones you pin stay where you put them), and only where a clip fits about as well as a photo.
  Immich rarely knows who is in a video, so the other videos of the days your people were photographed are included
  too (one where Immich recognised only other people is rarely suggested).
- **Opening text** over the first shot, and **Subtitles**: off, all lines, or the ones you choose.
- **Learning**: use what the app learned from your corrections, or start from scratch for this project.
  **This project's settings** fine-tunes how much each thing counts here.
- **Removed from this video**: the photos you took out with *Don't use*; tap one to restore it.

Photo quality and the sensitive-photo warnings need the photo analysis of the optional GPU worker. Without it, no
photo is recognised as sensitive: check the storyboard yourself.

The panel on the right sums up the video (shots with a photo, pinned, videos, warnings) and the **candidate
photos**: how many there are and how many are analysed on the GPU (quality and tags). If you change settings after
suggesting, it reminds you: **Suggest again** keeps the photos you pinned and may change the rest. If the GPU
computer is busy, suggesting waits for it (10 minutes at most), so that the photos are analysed first. If some
are still not analysed when it ends, it says how many.

While a long step runs, a bar under the title shows its progress and lets you cancel it.

### With your own images
For a video that is not about your Immich photos (a song to share somewhere, with its lyrics on screen), choose
**My own images** when you create it. In ② Photos, upload a few, drag them in, or paste the address of an image on the
internet; a couple are enough. Immich is not used.

- The **pace** becomes *By parts*: one image for each part of the song (from its `[Verse]`, `[Chorus]`… tags), split
  if it is long. The images take turns as soon as you add them, and **Subtitles** are switched on.
- In ③ Storyboard, **Change image** gives a shot the one you want (and pins it); camera, transitions and subtitles
  work as usual. **Spread the images again** takes turns anew, keeping the pinned shots.
- The images are kept with the project (and in its backups). Before sharing a video, check that you may use them.

## ③ Storyboard
Every shot as a card, grouped by the parts of the song, with its line. Click (or tap) a shot to open it in the editor
(a side panel on a computer, a full screen on a phone).

- **Show**: all, *with warnings*, *pinned*, *videos*, *subtitles*. **Review warnings** walks you through the shots
  that need a look: a sensitive photo, the same or a very similar photo twice, a movement that would pixelate.
- **Size**: cards with lyrics, or photos only.
- The bar at the top shows the song: click a part to jump to its shots.
- Each part's header gives the dates its photos go from and to, and stays in sight as you scroll; each shot
  shows its photo's date.

**In the shot editor**
- **Play shot with music**: a few seconds of that shot as it will look.
- **Change photo**: the chooser (below). **Don't use**: takes the photo out of this video and puts another.
- **Pin** (📌): keeps this photo when you suggest again. Pinning also marks its warnings as reviewed.
- **Swap with another shot**: then tap the other shot. **Paste Immich link**: puts the photo you copied in Immich.
- **Join with the previous one**: this shot drops its photo and the one before lasts until here, as one shot
  (🔗 on the tile). Join as many in a row as you like; **Split** on any of them gives it its own photo again, and
  the ones joined after it stay with it.
- **Length**: − and + move the cut to the next shot by one beat of the music (the next one gets as much longer or
  shorter); a video shot lasts no longer than its video (if the chosen part no longer fits, it starts earlier and says so). **Cut in two** splits it on the beat nearest the middle,
  and the second half gets another photo. Changing the pace makes the shots again (it warns you).
- **Why this photo**: the reasons (the line names a place or a month, smiling, favorite, from the album…) and its
  warnings.
- **Same burst**: other photos of the same moment; one tap to use another.
- **Camera**: the framing (zoom in or out, pan, whole photo, album photo, two album prints, diptych with the next
  shot or with another photo) and **How much it moves** (green is safe; yellow and red ask more resolution than the
  photo has). Album prints carry a handwritten text (month and year by default; you can write your own).
- **Transition** into the next shot: automatic (with the reason) or the one you choose.
- **Photo details**: date, place, people, what the AI sees, and its quality. For a video, play it and use *Start here*
  to choose the part the shot uses.
- **Subtitle on this shot** (with «Subtitles: Chosen»): puts the lines of the shot on the video.
- **More**: undo / redo and other actions.

**Change photo (the chooser)**
- Search (*beach, snow, cake…*) or paste an Immich link. The search finds videos too (unless the project has none),
  and, when **Any** of the people is enough, the other videos of the days your people were photographed. Clips too
  short for the shot come last.
- **Dates**: this part's dates (from the first to the last of its other photos, plus the margin you choose before and after),
  around the same time, ± 2 weeks, ± 2 months, any date, or the project's album. **People**: who must be
  in it; with several, choose for that shot whether **Any** of them is enough (the default) or **All** must be.
  **Sort by**: best for this shot, best-looking, closest in date, newest, oldest.
- Filters: hide photos already used, hide sensitive ones, only favorites, portrait or landscape, photos or videos.
- **Best matches** shows the photos that fit the line; **See all** every photo of those dates and people.
- At the top, the photos of the same burst.

Every change can be undone (Ctrl Z / Ctrl Shift Z, or the arrows at the top).

## ④ Video
- **Quick preview**: 360p, to check the storyboard in a couple of minutes.
- **Final video**: 1080p, 2K or 4K at 60 fps. The times shown are with the GPU computer; without it, it takes
  longer. If shots still have warnings, it tells you first.
- **Export for editing**: a zip for DaVinci Resolve, Premiere or Kdenlive (one clip per shot, the photos, the song,
  the timeline and the transitions); a README inside explains how to open it.
- The videos made appear in the list: play, download or delete them. If you change the storyboard after a video,
  it says that video is out of date.

## Projects: versions and locking
In the project's **⋯** menu:
- **Create a new version…**: a copy of the whole edit (song, photos, framing, texts, settings), without its videos,
  to try something different without touching the original.
- **Lock (finished)…**: keeps the project as it is: you can watch it and make videos, but not change it. *Unlock…*
  asks before.
- **Backup…** of this project, and **Delete project** (Immich photos are never touched).

## Learning
Every correction (changing a photo, *Don't use*, pinning) teaches the app which signals matter to you: smiles,
sharpness, the lyrics, favorites… The **Learning** page (from Home) shows:
- **What it has learned** and whether it is in use: it only applies once it guesses your choices clearly better than
  the factory settings. **Learn again** / **Start over…**.
- **How much each thing counts**: from *none* to *much more*, for every project. Each project can adjust it again in
  ② Photos → *This project's settings*.
- **Your corrections**, to remove the ones that were a test or a mistake, and **Projects**, to choose which ones
  teach the app.

What a video is *about* (summer, snow, beach) belongs to each project: its theme, dates and *Avoid*.

## Backups
**Backup** (Home, or a project's ⋯ menu) downloads a zip with the projects, their undo history and songs, what was
learned and the photo analysis; optionally the videos made. The photos stay in Immich. To restore it, see the README.

## Keyboard shortcuts (storyboard)
| Keys | Action |
|---|---|
| ← → · J K | Previous / next shot |
| Enter | Open the shot |
| Esc | Close |
| C | Change the photo |
| X | Don't use this photo |
| F | Pin / unpin |
| P | Play the shot with music |
| Ctrl Z / Ctrl Shift Z | Undo / redo |
| ? | Show the shortcuts |

## Tips
- Choose only the people the video is about: photos where only others appear count less.
- Write the lyrics with Suno's section tags: transitions follow the song's structure.
- Lines that name a month, a season, a place or a person pull photos that match.
- Make a quick preview before the final video, and pin the photos you are sure about before suggesting again.
- Without the GPU computer everything works except analysing new photos (quality and tags), and videos take
  longer.
