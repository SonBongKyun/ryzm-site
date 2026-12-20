"""When a headline belongs under Korea.

A story is Korea news when its headline or summary names a Korean person, company, market or
institution. A RYZM view that mentions Samsung is not enough: the Korea filter then fills up with
Tesla and OpenAI. retag() applies this to the deploy copy, and the Breaking publisher
(Shared/ryzm/tools/add_breaking.py) uses check() before it posts.
"""
import html
import re

KOREAN = re.compile(
    r"\b(?:Korean?s?|Koreans|Seoul|Busan|Incheon|Saemangeum|Yongin|Pyeongtaek|Pyongyang|KOSPI|Kospi|KOSDAQ|KRX|KOFIA|KTB|BOK|KEPCO|KHNP|KOGAS"
    r"|Samsung|SK (?:[Hh]ynix|Group|Telecom|Innovation|On|chair\w*|Square|Inc)|LG|Hyundai|Kia|Naver|Kakao|Hanwha|Daewoo|POSCO|Posco|Doosan"
    r"|Lotte|Shinhan|KB Financial|Hana (?:Bank|Financial)|Woori|Mirae|Coupang|Krafton|Celltrion|HD KSOE|HMM|Hanmi|Yoon|Lee Jae[- ]\w+|President Lee"
    r"|(?:trillion|billion|million|the|USD/KRW|dollar-)[ -]?won)\b|\bUSD/KRW\b|^Lee (?!Hsien)")
# First match wins. The words come from headlines already on the site.
TOPICS = (
    ("Policy", r"export[- ](?:control|licens|rule|curb)|chip (?:rules|curbs|export)|Commerce|Senat|Congress|\bHouse\b|lawmaker|\bRep\.|Justice Department|Democrats|Lutnick|smuggl|blacklist|Trump|regulat|attorneys? general|antitrust|lawsuit"
               r"|\bsues?\b|tariff|sanction|Pentagon|federal|minister|ministry|grants?\b|summit|impasse|police|court\b|(?-i:\bbills?\b)|\blaws?\b|\bban\b|EU (?:designates|expected|commission)|gatekeeper|AI (?:rules|safeguards)|nominee"),
    ("Credit", r"financing|credit line|\bbonds?\b|\bdebt\b|\bloans?\b|lenders?|default"),
    ("Equities", r"\bstocks?\b|\bshares?\b|\bIPO\b|US listing|buyback|\bvalu(?:ed|ation)\b|revenue (?:target|guidance)|investors|short seller|market cap|earnings"),
    ("Commodities", r"\boil\b|\bcrude\b|\bLNG\b|\bgold\b|\bcopper\b|power plants?|rare earth|lithium"),
    ("Crypto", r"\bcrypto|bitcoin|\bBTC\b|ethereum|\bether\b|stablecoin|Coinbase|Binance|Tether|\bUSDC\b|Upbit|Bithumb"),
)
TOPICS = tuple((name, re.compile(words, re.I)) for name, words in TOPICS)
COLOR = {"Rates": "high", "Funding": "blue", "FX": "blue", "Credit": "mid", "Korea": "green", "Equities": "ink",
         "Tech": "plum", "Crypto": "blue", "Commodities": "mid", "Policy": "ink"}
CARD = re.compile(r'<article class="card"[^>]*data-cat="Korea".*?</article>', re.S)
ROW = re.compile(r"<li\b.*?</li>", re.S)


def plain(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def is_korea(head, summary=""):
    # "Yonhap reports" names the paper, not the subject.
    return any(KOREAN.search(re.sub(r"\bYonhap\b", "", plain(t))) for t in (head, summary))


def topic(head):
    return next((name for name, words in TOPICS if words.search(plain(head))), "Tech")


def check(tag, head, summary=""):
    """The tag to publish."""
    return topic(head) if tag == "Korea" and not is_korea(head, summary) else tag


def part(pattern, text):
    m = re.search(pattern, text, re.S)
    return m[1] if m else ""


def retag(home):
    """Returns the page with every Korea row and card that has no Korean subject under its own topic."""
    def swap(block, head, summary):
        name = check("Korea", head, summary) if head else "Korea"
        if name == "Korea":
            return block
        block = block.replace('<span class="tag green">Korea</span>', '<span class="tag %s">%s</span>' % (COLOR[name], name), 1)
        return block.replace('data-cat="Korea"', 'data-cat="%s"' % name, 1)

    def card(m):
        return swap(m[0], part(r"<h3>(.*?)</h3>", m[0]), part(r'<p class="summary">(.*?)</p>', m[0]))

    def row(m):
        if ">Korea</span>" not in m[0]:
            return m[0]
        return swap(m[0], part(r"<summary>(.*?)</summary>", m[0]) or part(r'class="b-head">(.*?)<', m[0]), part(r'class="b-sum">(.*?)</p>', m[0]))

    a = home.find('<ul class="breaking-list">')
    b = home.find("</ul>", a)
    if 0 <= a < b:
        home = home[:a] + ROW.sub(row, home[a:b]) + home[b:]
    return CARD.sub(card, home)
