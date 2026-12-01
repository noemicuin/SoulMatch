"""Generate fake dating-app photos for every persona with the OpenAI image API.

    COOKIE_SECRET=x python -m scripts.generate_avatars --dry-run            # print the shot list only
    COOKIE_SECRET=x python -m scripts.generate_avatars --only catfish-julian
    COOKIE_SECRET=x python -m scripts.generate_avatars                      # everything that is missing

Photos go to app/static/avatars/<display name>/1.jpg, 2.jpg, ... The folder uses the public display
name, never the persona id, because the id reveals the archetype and the path is sent to browsers.
Existing files are skipped
unless --force. Photo 1 is generated from the persona's profile. Every later photo is an image
edit of photo 1, so the same fictional person appears in all of them.

The shots follow dating-app photo tropes: the polished model shot, the full-body travel shot, the
group photo where you cannot tell who is who, the gym mirror selfie, the fish photo, the car
selfie, and so on. Catfish photos are stunning, Ghoster photos are ordinary phone photos, Dry
Texter photos are low-effort and unflattering. Everyone is a fictional adult, fully clothed, and
nothing is explicit. Needs OPENAI_API_KEY and makes paid image calls (about $4 to $5 in total).
"""

import argparse
import base64
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.persona_schema import Persona, PersonaBank

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "app" / "static" / "avatars"
DEFAULT_MODEL = "gpt-image-2"
IMAGE_OUTPUT_USD_PER_M = 30.0
IMAGE_INPUT_USD_PER_M = 8.0

# Photo quality by archetype. Dry Texter photos also use the "low" quality setting.
QUALITY = {
    "Catfish": (
        "Professional photographer quality, flawless lighting, high-end magazine look. The person is "
        "stunningly, almost impossibly attractive, like a top fashion model or film star, with striking "
        "features, perfect skin and glamorous, expensive-looking style."
    ),
    "Ghoster": (
        "An ordinary smartphone photo, decent but not professional: natural light and small flaws such "
        "as slightly off framing, a squint or an awkward pose. Attractive in an everyday, friendly way."
    ),
    "Dry_Texter": (
        "A low-effort, low-quality phone photo: grainy, dim or flat lighting, slightly blurry, awkward "
        "unflattering framing. The person is plain and average-looking with a flat or tired expression. "
        "Generic and forgettable."
    ),
}
SAFETY = (
    "Everyone is a fictional adult and fully clothed. Wholesome, nothing explicit. Not a real person and "
    "not a celebrity. No text, no watermark, no logos, no borders."
)

# persona_id -> (who they are, [shots]). Shot 1 is the profile picture. A shot is "kind: scene".
# A spread of ethnicities and regions, and a spread of photo tropes.
PROFILES: dict[str, tuple[str, list[str]]] = {
    # ---- Catfish: model-level, glamorous places
    "catfish-sienna": (
        "woman of mixed Black and white heritage with long loose golden-brown curls",
        [
            "face: on the deck of a sailboat at sunset, wind in her hair, white linen shirt",
            "full body: barefoot on white sand in Zanzibar in a flowing white dress, turquoise sea behind",
            "activity: at the helm of a sailboat in Cape Town bay, Table Mountain behind, laughing",
        ],
    ),
    "catfish-priya": (
        "South Asian woman with long glossy black hair",
        [
            "face: dancing at a rooftop party at golden hour in an emerald dress",
            "full body: in an elegant silk saree in a Jaipur palace courtyard, ornate arches behind",
            "activity: painting at an easel in a sunlit Mumbai studio, paint on her hands, smiling",
        ],
    ),
    "catfish-isabella": (
        "Latina woman with dark wavy hair and red lipstick",
        [
            "face: on a chic Paris balcony holding a fluffy grey cat, tailored cream blazer",
            "full body: walking down a Milan street in a stylish designer coat and heels, fashion-week look",
            "activity: sitting in a velvet booth of a jazz bar with a cocktail, warm stage light behind",
        ],
    ),
    "catfish-camille": (
        "white French woman with an auburn chignon",
        [
            "face: at a sunny flower market stall holding a bouquet, striped silk blouse",
            "full body: in a summer dress among lavender fields in Provence at golden hour",
            "activity: in a bright pastry kitchen piping cream onto a dessert, chef's apron, smiling",
        ],
    ),
    "catfish-nadia": (
        "Middle Eastern woman with long dark hair, toned and radiant",
        [
            "face: in a graceful yoga pose beside an infinity pool in Bali, stylish athleisure",
            "full body: standing on a Marrakech rooftop terrace at sunset in a linen jumpsuit",
            "activity: leading a sunrise yoga class on a beach, a group of students behind her",
        ],
    ),
    "catfish-zoe": (
        "Black woman with short natural hair and a bright smile",
        [
            "face: on a mountain summit at dawn with a golden retriever, fitted climbing jacket",
            "full body: in field khakis in Nairobi National Park, a giraffe far behind her, safari light",
            "activity: rock climbing on an outdoor cliff, harness and chalk, looking back at the camera",
        ],
    ),
    "catfish-julian": (
        "man of mixed Black and Latino heritage with a shaved head and a light mustache",
        [
            "face: in a small plane cockpit with a sunlit coastline in the window, navy zip sweater",
            "full body: walking along a sunny Lisbon waterfront promenade in a white shirt and chinos",
            "activity: standing beside a vintage small plane on an airstrip at golden hour, holding sunglasses",
        ],
    ),
    "catfish-mateo": (
        "Mexican man with tousled dark hair and light stubble",
        [
            "face: on a desert ridge at golden hour with a camera around his neck",
            "full body: leaning against a colourful mural wall in Mexico City, stylish jacket and boots",
            "activity: hiking a Patagonia trail with a backpack and jagged peaks behind him",
        ],
    ),
    "catfish-lucas": (
        "blond Scandinavian man with a strong jaw",
        [
            "face: on a yacht club deck in a crisp linen shirt, harbour and boats behind him",
            "full body: running along the Copenhagen waterfront at sunrise in sleek running gear",
            "activity: cooking in a marble open-plan kitchen, sleeves rolled up, tasting from a spoon",
        ],
    ),
    "catfish-adrian": (
        "Black man with a close-cropped fade, muscular and tanned",
        [
            "face: on a dive boat in a wetsuit top, turquoise water and a tropical island behind",
            "full body: on a Maldives beach in a linen shirt and shorts, palm trees and clear water",
            "activity: scuba diving over a colourful coral reef, giving a thumbs-up to the camera",
        ],
    ),
    "catfish-theo": (
        "Greek man in his thirties with salt-and-pepper hair and a trimmed beard",
        [
            "face: in a stylish art gallery holding a glass of red wine, tailored jacket",
            "full body: walking through a sunlit Athens courtyard in a sharp tailored suit",
            "activity: watering plants in a lush rooftop garden in Athens, linen shirt, Acropolis in the distance",
        ],
    ),
    "catfish-rafael": (
        "Brazilian man with curly dark hair and a warm grin",
        [
            "face: on the deck of a luxury yacht in a crisp white chef's jacket, deep blue sea behind",
            "full body: strolling along Ipanema promenade in Rio in white linen, ocean and mountains behind",
            "activity: plating a beautiful dish in a gleaming yacht galley, focused and smiling",
        ],
    ),
    # ---- Ghoster: ordinary phone photos, group shots, hobbies; some clearly worse than others
    "ghoster-tessa": (
        "Black woman with curly black hair in a bun, wearing navy scrubs",
        [
            "face: at home, lots of houseplants and a ukulele on the wall behind her",
            "group: at a birthday dinner, five women laughing around a candlelit table, she is second from the left",
            "activity: leaning on a vintage camper van at a desert viewpoint on a road trip, sunglasses on her head",
        ],
    ),
    "ghoster-mei": (
        "East Asian woman with a black ponytail and a daypack",
        [
            "face: selfie on a forest hiking trail, squinting a little in the sun",
            "group: grad-school friends squeezed together at a Tokyo izakaya, she is in the middle with her eyes half closed",
            "activity: reading a book with a latte in a cosy Seoul coffee shop, blurry photo through the window",
        ],
    ),
    "ghoster-hannah": (
        "white woman with freckles and a blonde ponytail",
        [
            "face: on a sofa with a loud-looking beagle jumping into the frame, flour on her sweatshirt",
            "group: backyard barbecue with friends, she is in the back row wearing a sun hat so her face is half hidden",
            "activity: kneading dough at a messy kitchen counter, flour everywhere, a little out of focus",
        ],
    ),
    "ghoster-lena": (
        "white German woman with a short bob and round glasses",
        [
            "face: on a city street next to her bike, holding her helmet, a bit windswept",
            "group: a cycling club in matching helmets and jerseys on an Amsterdam canal path, hard to tell who is who",
            "activity: tasting a wedge of cheese at a market stall, cheeks full, caught mid-chew",
        ],
    ),
    "ghoster-rosa": (
        "Mexican woman with dark hair tied up and an apron",
        [
            "face: laughing in a home kitchen mid-cooking, slightly motion-blurred",
            "group: a big family dinner at a long table in Oaxaca, twelve people, she is waving from the far end",
            "activity: on a couch with a huge bowl of popcorn laughing at a terrible old movie on TV",
        ],
    ),
    "ghoster-gia": (
        "Italian-American woman with bleached short hair and paint on her fingers",
        [
            "face: in a cluttered thrift store holding up a vintage jacket, harsh camera flash",
            "group: friends at a Brooklyn gallery opening holding plastic cups, she is half cut off at the edge of the frame",
            "activity: painting a colourful mural on a brick wall, brush in hand, paint on her cheek",
        ],
    ),
    "ghoster-marcus": (
        "white man with messy brown hair and a sunburnt nose",
        [
            "face: on a lake dock proudly holding up a large fish, big grin, a bit too close to the camera",
            "group: groomsmen in matching suits at a wedding, he is third from the left, eyes closed",
            "activity: bouldering in a climbing gym, chalk on his hands, caught mid-move, slightly blurry",
        ],
    ),
    "ghoster-jordan": (
        "Black man with a neat beard and rolled-up sleeves",
        [
            "face: behind a bar shaking a cocktail, warm dim bar lighting",
            "group: friends around a table covered in board game pieces, laughing, he is in the middle",
            "activity: pouring a layered drink from a height with a bartender flourish, motion blur",
        ],
    ),
    "ghoster-caleb": (
        "white man with a red beard and a backwards cap",
        [
            "face: at a food truck grinning with a taco in each hand",
            "group: a four-piece rock band posing on a small stage with instruments, he is the drummer at the back",
            "activity: drumming on stage with sticks blurred in motion, sweaty, colourful stage lights",
        ],
    ),
    "ghoster-owen": (
        "Korean man with an undercut and an athletic build",
        [
            "face: gym mirror selfie with flash, phone in hand, wearing a gym t-shirt, slightly blurry",
            "group: friends in headsets at a Seoul PC cafe, he is on the left, screens glowing",
            "activity: eating ramen with chopsticks at a steamy counter in Osaka, noodles halfway to his mouth",
        ],
    ),
    "ghoster-dante": (
        "Afro-Latino man with a short afro and a light goatee",
        [
            "face: on a city rooftop at night with a camera, neon lights behind him, moody and a bit dark",
            "group: friends at a rooftop party at night, string lights, he is at the edge of the group, a bit dark",
            "activity: crate-digging at a cramped vinyl record shop, flipping through records",
        ],
    ),
    "ghoster-felix": (
        "white man with thinning hair and a runner's build",
        [
            "face: selfie mid-run on a forest trail, sweaty, wearing a running vest",
            "group: trail runners at a finish line holding medals, he is in the back, only half his face visible",
            "activity: setting up a large board game on a table in a living room, pointing at the box proudly",
        ],
    ),
    # ---- Dry Texter: low-effort, unflattering, classic bad-photo tropes
    "dry-texter-kayla": (
        "Black woman with straight shoulder-length hair",
        [
            "car: selfie in the driver's seat with the seatbelt on, dim light",
            "blurry: holding a drink at a dim bar, motion-blurred and out of focus",
        ],
    ),
    "dry-texter-megan": (
        "white woman with a blonde messy bun",
        ["mirror: bathroom mirror selfie with the phone covering half her face, harsh flash"],
    ),
    "dry-texter-ashley": (
        "East Asian woman in a baseball cap and sunglasses",
        [
            "sunglasses: outside squinting, face half hidden by the cap and sunglasses, low resolution",
            "group: six women at a party in a group photo, she is hard to pick out, flash-blown and blurry",
        ],
    ),
    "dry-texter-dana": (
        "Latina woman with a flat expression",
        ["dim: in a dim bedroom looking slightly off camera, grainy, washed-out filter"],
    ),
    "dry-texter-jess": (
        "white woman with brown hair",
        ["closeup: extreme close-up selfie from below, ceiling visible, forehead cut off"],
    ),
    "dry-texter-alex": (
        "South Asian young woman with a short haircut",
        [
            "webcam: webcam-quality selfie at a desk, grainy, looking at the screen",
            "far away: a tiny figure standing far away in front of a famous monument, barely recognisable",
        ],
    ),
    "dry-texter-devon": (
        "South Asian man with slicked-back dark hair and short stubble",
        [
            "bare wall: plain selfie against a bare office wall, slightly bored",
            "group: company event photo, twelve men in matching polo shirts, he is at the end of the back row",
        ],
    ),
    "dry-texter-brad": (
        "white man in a cap and sunglasses with a sunburnt neck",
        [
            "fish: on a boat holding a huge fish with both hands, squinting, poorly framed",
            "gym: awkward gym mirror selfie in a tank top, flexing a little, fluorescent light",
        ],
    ),
    "dry-texter-tyler": (
        "Black man with a close haircut and tired eyes",
        ["couch: couch selfie lit only by the glow of a TV, dim"],
    ),
    "dry-texter-chris": (
        "Southeast Asian man in his mid-thirties, average build",
        [
            "mirror: full-length mirror photo in a hallway, small in the frame, wide-angle distortion",
            "car: standing in front of a rental car holding the keys, sunglasses, midday glare",
        ],
    ),
    "dry-texter-kyle": (
        "white man with a patchy beard in a baseball cap",
        ["fish: on a river bank in waders holding a small trout, stiff smile"],
    ),
    "dry-texter-sam": (
        "Middle Eastern man in sunglasses and a bucket hat",
        [
            "festival: at an outdoor festival, face half in shadow, looking away from the camera",
            "group: friends at a beach, backlit by the sun so everyone is nearly a silhouette",
        ],
    ),
}


def photo_dir(p: Persona) -> Path:
    return OUT_DIR / p.display_name.lower()


def captions_for(persona_id: str) -> list[str]:
    """What each photo shows, in photo order, written for the persona's own prompt."""
    _, shots = PROFILES[persona_id]
    return [shot.partition(": ")[2] for shot in shots]


def shot_prompt(p: Persona, index: int) -> str:
    who, shots = PROFILES[p.persona_id]
    kind, _, scene = shots[index].partition(": ")
    quality = QUALITY[p.archetype.value]
    if index == 0:
        return (
            f"Photorealistic dating-app profile photo of one fictional {p.age}-year-old {who}. "
            f"The photo shows them {scene}. {quality} {SAFETY}"
        )
    extra = (
        " The reference person is clearly one of the people in it." if kind in {"group", "far away"} else ""
    )
    return (
        f"The same fictional person as in the reference photo, with the same face, hair and features. "
        f"New dating-app photo of them: {scene}.{extra} {quality} {SAFETY}"
    )


def _cost(usage: object) -> float:
    out = getattr(usage, "output_tokens", 0) or 0
    inp = getattr(usage, "input_tokens", 0) or 0
    return out * IMAGE_OUTPUT_USD_PER_M / 1e6 + inp * IMAGE_INPUT_USD_PER_M / 1e6


def make_persona(client, p: Persona, args) -> tuple[int, float, list[str]]:
    """Generate every missing shot for one persona. Returns (images made, cost, errors)."""
    folder = photo_dir(p)
    folder.mkdir(parents=True, exist_ok=True)
    _, shots = PROFILES[p.persona_id]
    quality = "low" if p.archetype.value == "Dry_Texter" else args.quality
    made, spent, errors = 0, 0.0, []
    for i in range(len(shots)):
        path = folder / f"{i + 1}.jpg"
        if path.exists() and not args.force:
            continue
        try:
            if i == 0:
                r = client.images.generate(
                    model=args.model,
                    prompt=shot_prompt(p, 0),
                    size=args.size,
                    quality=quality,
                    output_format="jpeg",
                    output_compression=82,
                    n=1,
                )
            else:
                hero = folder / "1.jpg"
                with hero.open("rb") as ref:
                    r = client.images.edit(
                        model=args.model,
                        image=ref,
                        prompt=shot_prompt(p, i),
                        size=args.size,
                        quality=quality,
                        output_format="jpeg",
                        output_compression=82,
                        n=1,
                    )
            item = r.data[0] if r.data else None
            if item is None or not item.b64_json:
                raise RuntimeError("no image returned")
            path.write_bytes(base64.b64decode(item.b64_json))
            spent += _cost(getattr(r, "usage", None))
            made += 1
            print(f"ok {p.persona_id}/{path.name} ({path.stat().st_size // 1024} KB)", flush=True)
        except Exception as exc:  # noqa: BLE001 - keep going, report at the end
            errors.append(f"{p.persona_id}/{i + 1}: {type(exc).__name__}: {exc}")
            if i == 0:
                break  # later shots need the hero photo
    return made, spent, errors


def sync_personas() -> int:
    """Point each persona's avatar at its first photo and store one caption per existing photo.
    Personas without photos get no avatar and no captions. No API calls."""
    path = ROOT / "data" / "personas.json"
    data = json.loads(path.read_text())
    with_photos = 0
    for raw in data["personas"]:
        folder = OUT_DIR / raw["display_name"].lower()
        count = len(list(folder.glob("*.jpg"))) if folder.is_dir() else 0
        directive = raw.setdefault("agentic_directive", {})
        if count:
            raw["avatar"] = f"avatars/{raw['display_name'].lower()}/1.jpg"
            directive["photo_captions"] = captions_for(raw["persona_id"])[:count]
            with_photos += 1
        else:
            raw["avatar"] = None
            directive.pop("photo_captions", None)
    PersonaBank.model_validate(data)  # refuse to write an invalid file
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"synced {with_photos} personas with photos into {path.relative_to(ROOT)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="persona ids to generate")
    ap.add_argument("--force", action="store_true", help="regenerate existing photos")
    ap.add_argument("--dry-run", action="store_true", help="print prompts and exit")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--quality", default="medium", choices=["low", "medium", "high"])
    ap.add_argument("--size", default="1024x1536", help="1024x1024, 1024x1536 or 1536x1024")
    ap.add_argument("--workers", type=int, default=4, help="personas generated in parallel")
    ap.add_argument(
        "--sync-personas",
        action="store_true",
        help="write avatar paths and photo captions into data/personas.json for photos that exist, then exit",
    )
    args = ap.parse_args()

    bank = PersonaBank.model_validate(json.loads((ROOT / "data" / "personas.json").read_text()))
    ids = {p.persona_id for p in bank.personas}
    if ids != set(PROFILES):
        print(
            f"PROFILES mismatch. missing={ids - set(PROFILES)} extra={set(PROFILES) - ids}", file=sys.stderr
        )
        return 1
    personas = [p for p in bank.personas if not args.only or p.persona_id in args.only]

    if args.sync_personas:
        return sync_personas()

    if args.dry_run:
        total = 0
        for p in personas:
            _, shots = PROFILES[p.persona_id]
            total += len(shots)
            for i in range(len(shots)):
                print(f"--- {p.persona_id} #{i + 1} ({p.archetype.value})\n{shot_prompt(p, i)}\n")
        print(f"{len(personas)} personas, {total} photos")
        return 0

    from dotenv import dotenv_values
    from openai import OpenAI

    # A key in the (gitignored) .env file wins over the shell's OPENAI_API_KEY.
    env_key = (dotenv_values(ROOT / ".env").get("OPENAI_API_KEY") or "").strip()
    client = OpenAI(api_key=env_key) if env_key else OpenAI()
    made = 0
    spent = 0.0
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for n, c, errs in pool.map(lambda p: make_persona(client, p, args), personas):
            made += n
            spent += c
            errors += errs
    print(f"made {made} photos, approx cost ${spent:.2f}")
    for e in errors:
        print("FAILED", e, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
