"""Draws a line with a card: color strip, name, note, mana cost and, in a draft, its win rate. Also what's new."""

from PIL import Image, ImageDraw, ImageTk

from sidekick.changelog import News
from sidekick.render import Average, Deck, Rating, rating_text

PANEL, TEXT, DIM, GOLD = "#1C2331", "#EDE6D6", "#8C93A3", "#D9B45B"
INK = "#1C2330"  # letters on mana symbols; not PANEL, which Windows doesn't draw
MANA = {"W": "#F3E9C6", "U": "#6FA8DC", "B": "#A99BB0", "R": "#E07A5F", "G": "#6DB07A", "*": GOLD}
COLORLESS = "#B9BEC9"
SECTIONS = {"New": GOLD, "Fixed": MANA["G"]}
FULL_BAR = 8  # percentage points from the average that fill half of the bar column


def pip(symbol, size, cache):
    """Image of a mana symbol's circle; hybrid ones are split in two."""
    if (symbol, size) not in cache:
        colors = [MANA.get(s, COLORLESS) for s in symbol.strip("()").split("/") if s != "P"]
        big = 4 * size  # drawn large and scaled down: tkinter's own circles have jagged edges
        image = Image.new("RGB", (big, big), PANEL)
        draw = ImageDraw.Draw(image)
        draw.ellipse((0, 0, big - 1, big - 1), fill=colors[0])
        if len(colors) > 1:
            draw.pieslice((0, 0, big - 1, big - 1), -45, 135, fill=colors[1])
        cache[symbol, size] = ImageTk.PhotoImage(image.resize((size, size), Image.LANCZOS))
    return cache[symbol, size]


def fit(text, font, width):
    """The text, cut off with ... if it is wider than width."""
    if font.measure(text) <= width:
        return text
    while text and font.measure(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def rating_color(rating):
    return GOLD if rating.best else DIM if rating.gain is not None and rating.gain < 0 else TEXT


def draw_rating(canvas, rating, right, height, font, color):
    """Win rates and the bar from the average. -> where the space left of them ends"""
    line = font.metrics("linespace")
    middle, gap = height // 2, line // 2
    brackets = font.measure(" (00.0)") if rating.pair is not None else 0  # also without any, to line up the rates
    if right - brackets > 18 * line:  # otherwise the name needs the room
        half = 2 * line
        center = right - half
        if rating.gain is not None:
            end = center + round(half * max(-1, min(rating.gain / FULL_BAR, 1)))
            thick = max(2, line // 6)
            canvas.create_rectangle(
                min(center, end), middle - thick, max(center, end), middle + thick, fill=color, width=0
            )
        canvas.create_line(center, 3, center, height - 3, fill=DIM)
        right = center - half - gap
    if not rating.pair:
        right -= brackets
    canvas.create_text(right, middle, anchor="e", font=font, fill=color, text=rating_text(rating))
    return right - font.measure("00.0") - (brackets if rating.pair else 0) - gap


def draw_news(canvas, news, font):
    line, width = font.metrics("linespace"), canvas.winfo_width()
    family, size = font.actual("family"), font.cget("size")
    canvas.delete("all")
    if news.kind == "version":
        base = round(line * 2.1)
        canvas.create_text(0, base, anchor="sw", font=(family, round(size * 1.6), "bold"), fill=TEXT, text=news.text)
        baseline = base - round(font.metrics("descent") * 0.6)  # the larger font reaches further below its own
        canvas.create_text(width, baseline, anchor="se", font=font, fill=DIM, text=news.note)
        height = base
    elif news.kind == "section":
        color = SECTIONS.get(news.text, TEXT)
        canvas.create_text(0, line // 2, anchor="nw", font=(family, size, "bold"), fill=color, text=news.text)
        height = round(line * 1.7)
    else:
        strip = max(3, line // 4)
        left, gap, bottom = strip + line // 2, line // 5, 0
        for text, color in ((news.text, TEXT), (news.note, DIM)):
            if text:
                item = canvas.create_text(
                    left, bottom + gap, anchor="nw", font=font, fill=color, text=text, width=max(1, width - left)
                )
                bottom = canvas.bbox(item)[3]
        canvas.create_rectangle(0, gap, strip, bottom, fill=SECTIONS.get(news.section, TEXT), width=0)
        height = bottom + line // 2
    canvas.configure(height=height)


def draw_average(canvas, average, font, small, cache):
    """Like "Set average 55.8% (UR 56.4%)", with the pair as mana symbols, framed in gold if the user chose it.
    Without a pair, empty circles stand in for them. All that is tagged "pair": a click on it picks one."""
    line = font.metrics("linespace")
    height, size = round(line * 1.4), round(line * 0.95)
    middle, x = height // 2, 0
    canvas.delete("all")

    def write(text):
        nonlocal x
        x = canvas.bbox(canvas.create_text(x, middle, anchor="w", font=font, fill=TEXT, text=text))[2]

    write(f"Set average {average.rate:.1f}% (")
    pad = 3 if average.chosen else 0  # room for the frame
    start = x = x + pad
    for symbol in average.pair or "  ":
        if symbol.strip():
            canvas.create_image(x, middle, anchor="w", image=pip(symbol, size, cache), tags="pair")
            canvas.create_text(x + size / 2, middle, font=small, fill=INK, text=symbol, tags="pair")
        else:
            canvas.create_oval(x, middle - size // 2, x + size - 1, middle + size // 2, outline=DIM, tags="pair")
        x += size + 2
    x += pad - 2
    if average.chosen:
        canvas.create_rectangle(
            start - pad, middle - size // 2 - pad, x, middle + size // 2 + pad, outline=GOLD, tags="pair"
        )
    arrow = canvas.create_text(x + 2, middle, anchor="w", font=small, fill=DIM, text="▾", tags="pair")
    x = canvas.bbox(arrow)[2] + (line // 4 if average.pair else 0)
    write(f"{average.in_pair:.1f}%)" if average.in_pair else "no data)" if average.pair else ")")
    canvas.configure(height=height)


def draw_deck(canvas, deck, font, small, cache):
    """A line of the deck table: the pair as mana symbols, framed in gold if you draft it, then its win rates."""
    line = font.metrics("linespace")
    height, size, right = round(line * 1.4), round(line * 0.95), canvas.winfo_width()
    middle, pad, x = height // 2, 3, 3
    column = font.measure("With splash") + line  # the widest heading, and room between the columns
    canvas.delete("all")
    for symbol in deck.pair:
        canvas.create_image(x, middle, anchor="w", image=pip(symbol, size, cache))
        canvas.create_text(x + size / 2, middle, font=small, fill=INK, text=symbol)
        x += size + 2
    if deck.current:
        canvas.create_rectangle(0, middle - size // 2 - pad, x - 2 + pad, middle + size // 2 + pad, outline=GOLD)
    for i, text in enumerate(reversed(deck.rates)):
        canvas.create_text(
            right - i * column, middle, anchor="e", font=font, fill=TEXT if deck.pair else DIM, text=text
        )
    canvas.configure(height=height)


def draw_row(canvas, row, card, font, small, cache):
    """row: Rating, Row, Average, Deck or News. font and small: for the text and for the letters in mana symbols.
    cache: dict that keeps the symbols."""
    if isinstance(row, News):
        return draw_news(canvas, row, font)
    if isinstance(row, Average):
        return draw_average(canvas, row, font, small, cache)
    if isinstance(row, Deck):
        return draw_deck(canvas, row, font, small, cache)
    line = font.metrics("linespace")
    height, left, right = round(line * 1.4), 0, canvas.winfo_width()
    middle, gap, size = height // 2, line // 2, round(line * 0.95)
    canvas.delete("all")
    wrapped = ()
    if isinstance(row, Rating):
        name, note, symbols = card.name, "", card.symbols
        color = rating_color(row)
        right = draw_rating(canvas, row, right, height, font, color)
    else:
        name, note, symbols, color = row.name, row.note, row.symbols, TEXT
        if card:
            left = font.measure("00")
            canvas.create_text(left, middle, anchor="e", font=font, fill=DIM, text=row.lead)
            left += gap
        elif font.measure(name) + gap + len(symbols) * (size + 2) > right:
            wrapped, symbols = symbols, ()  # the opponent's mana: on lines of their own below the text

    if card:
        strip = max(3, line // 4)
        fill = GOLD if len(card.colors) > 1 else MANA.get("".join(card.colors), COLORLESS)
        canvas.create_rectangle(left, 2, left + strip, height - 2, fill=fill, width=0, tags="strip")
        strip_left, left = left, left + strip + gap

    def draw_symbol(symbol, x, y):
        canvas.create_image(x, y, anchor="w", image=pip(symbol, size, cache))
        if "/" not in symbol:  # two letters don't fit; the two colors say it
            canvas.create_text(x + size / 2, y, font=small, fill=INK, text=symbol)

    for symbol in reversed(symbols):
        right -= size
        draw_symbol(symbol, right, middle)
        right -= 2
    right -= gap * bool(symbols)

    if card or note:
        name = fit(name, font, right - left)
        canvas.create_text(left, middle, anchor="w", font=font, fill=color, text=name)
    else:  # the opponent's line: wraps, with the mana below
        text = canvas.create_text(
            left, middle - line // 2, anchor="nw", font=font, fill=color, text=name, width=max(1, right - left)
        )
        middle = canvas.bbox(text)[3] - line // 2  # of the last line
        height = middle + round(line * 0.7)
    x, y, last = right, middle + line // 6, None  # right: the first symbol starts a new line
    for symbol in wrapped:
        x += gap // 2 * (symbol != last)  # a little apart by color, to count them at a glance
        if x + size > right:
            x, y = left, y + size + line // 6
        draw_symbol(symbol, x, y)
        x, last = x + size + 2, symbol
    if wrapped:
        height = y + round(line * 0.7)
    if note:
        after = left + font.measure(name) + gap
        if after + font.measure(note) <= right:
            canvas.create_text(after, middle, anchor="w", font=font, fill=DIM, text=note)
        else:
            below = canvas.create_text(
                left,
                middle + line // 2,
                anchor="nw",
                font=font,
                fill=DIM,
                text=note,
                width=max(1, canvas.winfo_width() - left),
            )
            height = canvas.bbox(below)[3] + line // 5
            canvas.coords("strip", strip_left, 2, strip_left + strip, height - 2)
    canvas.configure(height=height)
