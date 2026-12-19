"""Guide tab."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTextBrowser


GUIDE_HTML = """
<style>
 h2 { color:@ACC@; margin-top:18px; } b { color:#f3f4f6; } p, li { line-height:150%; }
 .box { background:#1b1e27; }
</style>
<h1>Getting started</h1>
<p>Singing in tune is a skill: your ear hears a note, your voice tries to match it, and you learn by
noticing the difference. This app makes that difference visible so you can correct it.
<b>Use headphones</b> when playing music or tones so the microphone only hears you.</p>

<h2>Reading the screen</h2>
<ul>
<li><b>Note name</b> (e.g. <b>A3</b>): the letter is the note, the number is the octave. Middle C is C4.
Lower voices usually sit around octave 2–3, higher voices around 3–5.</li>
<li><b>Cents (¢)</b>: a semitone is 100 cents. Within ±10¢ sounds in tune to most people; ±25¢ is close;
beyond that listeners hear it as off.</li>
<li><b>Flat / sharp</b>: flat means a bit too low, sharp a bit too high.</li>
<li><b>The pitch graph</b>: each row is a note, your voice is the line. A flat horizontal line is a steady note.</li>
</ul>

<h2>Warble vs. vibrato</h2>
<p><b>Warble (wobble)</b> is an uneven, shaky pitch, usually from unsteady airflow, tension or tiredness.
<b>Vibrato</b> is a regular, even wave (about 5–7 times a second) that develops naturally in a relaxed,
well-supported voice. The Live tab tells them apart: an irregular wobble shows as <i>Wobbly</i> or
<i>A bit shaky</i>, a regular wave shows as <i>Vibrato</i>. As a beginner, aim for a steady straight tone first;
vibrato tends to appear by itself later.</p>

<h2>Match a note (ear training)</h2>
<p>Click any key on the keyboard in <b>Match a note</b> and a steady tone plays. Sing it back and keep the
needle in the green until the bar fills. If you can't find it, slide slowly up or down on an "ah" until the
gauge turns green. Once that's easy, switch to <b>Play it for 2 s, then sing from memory</b>: this is the
real skill of singing in tune, hearing a note in your head and landing on it without help.</p>

<h2>A 15-minute daily routine</h2>
<ol>
<li><b>Warm up (3 min)</b>: lip trills or humming, sliding gently up and down. Use the Live tab to watch the slide.</li>
<li><b>Long tones (3 min)</b>: Exercises → Long tones. Aim for a green, flat line and a high steadiness score.</li>
<li><b>Pitch match (3 min)</b>: listen, then sing back. This trains your ear-to-voice link.</li>
<li><b>Scales (3 min)</b>: five-note scale moving up by semitones, staying in your comfortable range.</li>
<li><b>Sing along (3 min+)</b>: load a vocal split from Applio and sing a phrase on loop until it goes green.</li>
</ol>

<h2>Breath and posture basics</h2>
<ul>
<li>Stand or sit tall with relaxed shoulders. Breathe low: your belly and lower ribs should expand,
not your shoulders lift.</li>
<li>Let the air out slowly and evenly. Most pitch wobble comes from air that surges or runs out.</li>
<li>Keep the jaw loose and the throat open, like the start of a yawn.</li>
<li>Going flat often means not enough energy or support; going sharp often means pushing or tension.</li>
</ul>

<h2>Growing your range safely</h2>
<ul>
<li>Your range map fills in as you sing. Range grows slowly over weeks — gentle and often beats hard and rarely.</li>
<li>Never push through pain, scratchiness or hoarseness. Stop and rest if your voice feels tired.</li>
<li>Drink water, warm up before high or loud singing, and skip practice when you're ill.</li>
<li>If you have ongoing pain or hoarseness, see a doctor or a qualified voice teacher.</li>
</ul>

<h2>Using your Applio vocal splits</h2>
<p>In <b>Sing Along</b>, choose <b>From Applio…</b> and pick a vocal split (the isolated singer).
The app reads its melody and draws it as the target line. Add the matching instrumental as the
backing track to sing over the music, and turn the guide vocal down as you get more confident.
Tick <b>Any octave counts</b> if the original singer is far higher or lower than you. Use <b>Set loop start /
end</b> to drill one difficult phrase, then <b>Listen back</b> to hear your take.</p>

<h2>If the timing looks off</h2>
<p>If your line always sits a little to the right of the target while you're singing in time, open the
Settings tab and raise <b>Latency correction</b> until the two line up. Bluetooth headphones add a lot of
delay; wired headphones work best.</p>
"""


def guide_html():
    from .theme import T
    return GUIDE_HTML.replace('@ACC@', T.hex['ACC2'])


def guide_widget():
    t = QTextBrowser()
    t.setOpenExternalLinks(True)
    t.setHtml(guide_html())
    t.setObjectName('guide')
    return t
