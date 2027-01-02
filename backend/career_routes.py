"""The endpoints of a career. Pages are GET, everything that changes something isn't.

Slow things answer with a job (careers.Job): ask /api/jobs/<id> until it is done.
"""
import csv
import io
import json
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from backend import career_actions as act
from backend import career_views as show
from backend import auth, games, lab_views, limits, schemas
from backend.auth import Key, Mine, Owner
from backend.careers import Careers
from backend.common import reply
from backend.limits import Limit, who
from basketball_sim.analytics import dynasty
from basketball_sim.analytics.uploads import formats, store
from basketball_sim.engine import designs, looks
from basketball_sim.simulation.career import list_careers
from basketball_sim.simulation.league import names as league_names

QUICK = 1.0   # seconds to wait before a job is reported as still running
BIGGEST_UPLOAD = int(os.environ.get("BIGGEST_UPLOAD_MB", 200)) * 2**20
CAREERS_PER_USER = int(os.environ.get("CAREERS_PER_USER", 1))  # with a login. 0: no limit
UPLOADS_PER_USER = int(os.environ.get("UPLOADS_PER_USER_MB", 0)) * 2**20  # in the Analytics Lab, all together. 0: no limit
CAREERS_PER_HOUR = int(os.environ.get("CAREERS_PER_HOUR", 0))  # 0: no limit

router = APIRouter(prefix="/api", dependencies=[Depends(auth.owner)])
careers = Careers()
new_careers = Limit(CAREERS_PER_HOUR, 3600, "You have started a lot of careers in the last hour.")
datasets = lab_views.Datasets()
Several = Annotated[list[str], Query()]
YearsOut = Annotated[int, Query(ge=0, le=2)]


def started(job):
    return reply(job.view(QUICK))


async def upload(request):
    """The body of the request, a file."""
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > BIGGEST_UPLOAD:
            raise HTTPException(413, "That file is too big.")
    return bytes(raw)


def download(data, name, kind):
    return Response(data, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------------------------
# Starting and opening
# ---------------------------

@router.get("/careers")
def saved_careers(owner: Owner):
    return reply([{"slug": slug, "saved": saved} for slug, saved in list_careers(owner)])


@router.get("/new-career")
def new_career(owner: Owner, season: str = "", names: str = ""):
    return reply({**act.new_career_choices(season, names, owner), "most": most_careers()})


def most_careers():
    """How many one user can have. 0: any number."""
    return CAREERS_PER_USER if auth.login else 0


@router.post("/careers")
def start_career(body: schemas.NewCareer, request: Request, owner: Owner):
    slug = act.check_new(body, owner)
    with new_careers.turn(who(request, owner)):
        job = careers.create(Key(owner, slug), "Setting up the league", lambda: act.create(body, owner), most_careers())
    return started(job)


@router.delete("/careers/{slug}")
def delete_career(slug: Mine):
    careers.delete(slug)
    return saved_careers(slug.owner)


@router.get("/jobs/{job_id}")
def job(job_id: str, owner: Owner):
    return started(careers.job(job_id, owner))


@router.get("/names")
def names_file():
    """The default names, to change and upload."""
    return download(json.dumps(league_names.load(), indent=1, ensure_ascii=False).encode(), "league_names.json", "application/json")


@router.get("/names/uploaded")
def uploaded_names(owner: Owner):
    """The names to choose from: {key: title}."""
    return reply(league_names.packs(owner))


@router.delete("/names/{key}")
def delete_names(key: str, owner: Owner):
    league_names.remove_upload(key, owner)
    return reply(league_names.packs(owner))


@router.post("/names")
async def upload_names(request: Request, owner: Owner):
    key = await run_in_threadpool(league_names.save_upload, await upload(request), owner)
    return reply({"key": key, "names": league_names.packs(owner)})


# ---------------------------
# Pages
# ---------------------------

@router.get("/careers/{slug}")
def career(slug: Mine):
    busy = careers.running(slug)
    return reply({"job": busy.view()} if busy else careers.view(slug, show.shell))


def page(path, look):
    """A page that needs nothing but the career."""
    @router.get(f"/careers/{{slug}}/{path}", name=f"career_{path.replace('/', '_')}")
    def endpoint(slug: Mine):
        return reply(careers.view(slug, look))


for _path, _look in {"home": show.home, "news": show.news, "live": show.live, "roster": show.roster, "development": show.development,
                     "gameplans": show.gameplan_opponents, "plays": show.plays, "schedule": show.schedule, "events": show.events,
                     "next-schedule": show.next_schedule, "polls": show.polls, "brackets": show.brackets,
                     "postseason": show.postseason, "team-stats": show.team_stats, "draft": show.draft, "nil": show.nil,
                     "history": show.history}.items():
    page(_path, _look)


@router.get("/careers/{slug}/settings")
def settings(slug: Mine):
    return reply({**careers.view(slug, show.settings), "packs": league_names.packs(slug.owner)})


@router.get("/careers/{slug}/gameplans/{opponent}")
def gameplan(slug: Mine, opponent: str):
    return reply(careers.view(slug, lambda c: show.gameplan(c, opponent)))


@router.get("/careers/{slug}/box/{index}")
def box(slug: Mine, index: int):
    return reply(careers.view(slug, lambda c: show.box(c, index)))


@router.get("/careers/{slug}/teams/{team}")
def team(slug: Mine, team: str):
    return reply(careers.view(slug, lambda c: show.team(c, team)))


@router.get("/careers/{slug}/standings")
def standings(slug: Mine, conference: str = ""):
    return reply(careers.view(slug, lambda c: show.standings(c, conference)))


@router.get("/careers/{slug}/conference-polls")
def conference_polls(slug: Mine, conference: str = ""):
    return reply(careers.view(slug, lambda c: show.conference_polls(c, conference)))


@router.get("/careers/{slug}/picks")
def picks(slug: Mine, conference: str = ""):
    return reply(careers.view(slug, lambda c: show.picks(c, conference)))


@router.get("/careers/{slug}/computer")
def computer(slug: Mine, conference: str = ""):
    return reply(careers.view(slug, lambda c: show.computer(c, conference)))


@router.get("/careers/{slug}/awards")
def awards(slug: Mine, conference: str = ""):
    return reply(careers.view(slug, lambda c: show.award_page(c, conference)))


@router.get("/careers/{slug}/players")
def players(slug: Mine, team: str = "", conference: str = "", position: Several = [], min_games: int | None = None, sort: str = "PPG"):
    return reply(careers.view(slug, lambda c: show.player_stats(c, team, conference, position, min_games, sort)))


@router.get("/careers/{slug}/leaders/{stat}")
def leaders(slug: Mine, stat: str):
    return reply(careers.view(slug, lambda c: show.leaders(c, stat)))


@router.get("/careers/{slug}/tables/{name}")
def table(slug: Mine, name: str, mine: bool = True):
    return reply(careers.view(slug, lambda c: show.table(c, name, mine)))


@router.get("/careers/{slug}/tables/{name}/csv")
def table_csv(slug: Mine, name: str):
    return download(careers.view(slug, lambda c: show.table_csv(c, name)), f"{slug}_{name}.csv", "text/csv")


@router.get("/careers/{slug}/recruiting")
def recruiting(slug: Mine, years_out: YearsOut = 0, stars: Annotated[list[int], Query()] = [], position: Several = [], interest: Several = [],
               limit: Annotated[int, Query(ge=1, le=600)] = 150, mine: bool = False,
               kind: Annotated[list[Literal["HS", "Transfer"]], Query()] = ["HS", "Transfer"]):
    return reply(careers.view(slug, lambda c: show.recruiting(c, years_out, stars, position, interest, limit, mine, kind)))


@router.get("/careers/{slug}/recruiting/recruits/{recruit}")
def recruit(slug: Mine, recruit: str, years_out: YearsOut = 0):
    return reply(careers.view(slug, lambda c: show.recruit(c, recruit, years_out)))


@router.get("/careers/{slug}/classes")
def classes(slug: Mine, year: int | None = None):
    return reply(careers.view(slug, lambda c: show.classes(c, year)))


@router.get("/careers/{slug}/classes/{year}/{team}")
def team_class(slug: Mine, year: int, team: str):
    return reply(careers.view(slug, lambda c: show.team_class(c, year, team)))


# ---------------------------
# Playing
# ---------------------------

@router.post("/careers/{slug}/play", dependencies=[Depends(limits.game)])
def play(slug: Mine, body: schemas.Play):
    def work(c, job):
        job.watch = lambda: act.progress(c)
        return act.play(c, body.what)
    return started(careers.start(slug, act.PLAY[body.what][0], work))


@router.post("/careers/{slug}/offseason")
def begin_offseason(slug: Mine):
    return started(careers.start(slug, "Graduations, the Pro Basketball Draft, development and the transfer portal", lambda c, job: act.begin_offseason(c)))


@router.post("/careers/{slug}/signing-day")
def finish_offseason(slug: Mine):
    return started(careers.start(slug, "Recruits are deciding", lambda c, job: act.finish_offseason(c)))


@router.post("/careers/{slug}/live", dependencies=[Depends(limits.game)])
def tip_off(slug: Mine):
    return started(careers.start(slug, "Getting to game day", lambda c, job: act.tip_off(c)))


@router.post("/careers/{slug}/live/finish")
def finish_live(slug: Mine):
    return started(careers.start(slug, "Finishing the day's games", lambda c, job: act.finish_live(c)))


def live(slug, method, *args, **kwargs):
    return reply(careers.step(slug, lambda c: act.live(c, method, *args, **kwargs), wait=method == "advance"))


@router.post("/careers/{slug}/live/advance")
def live_advance(slug: Mine, body: schemas.Advance):
    return live(slug, "advance", body.until)


@router.post("/careers/{slug}/live/timeout")
def live_timeout(slug: Mine):
    return live(slug, "call_timeout")


@router.patch("/careers/{slug}/live/tactics")
def live_tactics(slug: Mine, body: schemas.Tactics):
    return live(slug, "set_tactics", **body.model_dump(exclude_unset=True))


@router.put("/careers/{slug}/live/lineup")
def live_lineup(slug: Mine, body: schemas.Lineup):
    return live(slug, "set_lineup", body.players)


@router.put("/careers/{slug}/live/substitutions")
def live_substitutions(slug: Mine, body: schemas.Substitutions):
    return live(slug, "auto_subs", body.automatic)


# ---------------------------
# Running the team
# ---------------------------

def change(slug, action, *args):
    return reply(careers.change(slug, lambda c: action(c, *args)))


@router.put("/careers/{slug}/rotation")
def rotation(slug: Mine, body: schemas.Rotation):
    return change(slug, act.rotation, body.minutes, body.starters)


@router.put("/careers/{slug}/strategy")
def strategy(slug: Mine, body: schemas.Strategy):
    def save(c):
        c.set_strategy(body.pace, body.threes)
        return act.say("Strategy saved.")
    return change(slug, save)


@router.put("/careers/{slug}/scheme")
def scheme(slug: Mine, body: schemas.Playbook):
    return change(slug, act.scheme, body.model_dump(exclude_none=True))


@router.post("/careers/{slug}/plays")
def save_play(slug: Mine, body: schemas.Design):
    return change(slug, act.save_play, body.design, body.replaces)


@router.delete("/careers/{slug}/plays/{name}")
def delete_play(slug: Mine, name: str):
    return change(slug, act.delete_play, name)


@router.post("/plays/check")
def check_play(body: schemas.Design):
    """What a play gives you, before it is saved."""
    return designs.report(designs.clean(body.design))


@router.post("/careers/{slug}/plays/practice", dependencies=[Depends(limits.game)])
def practice_play(slug: Mine, body: schemas.Design):
    return started(careers.start(slug, "Practicing the play", lambda c, job: act.practice_play(c, body.design, job)))


@router.post("/careers/{slug}/defenses")
def save_defense(slug: Mine, body: schemas.Design):
    return change(slug, act.save_defense, body.design, body.replaces)


@router.delete("/careers/{slug}/defenses/{name}")
def delete_defense(slug: Mine, name: str):
    return change(slug, act.delete_defense, name)


@router.post("/defenses/check")
def check_defense(body: schemas.Design):
    """What a defense takes away and gives up, before it is saved."""
    return looks.report(looks.clean(body.design))


@router.post("/careers/{slug}/defenses/practice", dependencies=[Depends(limits.game)])
def practice_defense(slug: Mine, body: schemas.Design):
    return started(careers.start(slug, "Practicing the defense", lambda c, job: act.practice_defense(c, body.design, job)))


@router.post("/careers/{slug}/call-sheet/staff")
def staff_call_sheet(slug: Mine):
    return change(slug, act.staff_call_sheet)


@router.put("/careers/{slug}/call-sheet")
def call_sheet(slug: Mine, body: schemas.CallSheet):
    return change(slug, act.call_sheet, body)


@router.put("/careers/{slug}/training")
def training(slug: Mine, body: schemas.Training):
    return change(slug, act.training, body)


@router.put("/careers/{slug}/gameplans/{opponent}")
def save_gameplan(slug: Mine, opponent: str, body: schemas.Gameplan):
    return change(slug, act.gameplan, opponent, body.plan())


@router.delete("/careers/{slug}/gameplans/{opponent}")
def clear_gameplan(slug: Mine, opponent: str):
    return change(slug, act.gameplan, opponent, None)


@router.post("/careers/{slug}/gameplans/{opponent}/staff")
def staff_gameplan(slug: Mine, opponent: str):
    return change(slug, act.staff_gameplan, opponent)


@router.post("/careers/{slug}/gameplans/{opponent}/test", dependencies=[Depends(limits.game)])
def test_gameplan(slug: Mine, opponent: str, body: schemas.Gameplan):
    return started(careers.start(slug, "Testing the gameplans", lambda c, job: act.test_gameplans(c, opponent, body.plan(), job)))


# ---------------------------
# Next season's schedule
# ---------------------------

@router.get("/careers/{slug}/next-schedule/{team}")
def next_opponents(slug: Mine, team: str):
    return reply(careers.view(slug, lambda c: show.next_opponents(c, team)))


@router.put("/careers/{slug}/invitations/{event}")
def answer_invitation(slug: Mine, event: str, body: schemas.Invitation):
    return change(slug, act.answer_invitation, event, body.yes)


@router.post("/careers/{slug}/next-schedule/{team}")
def ask_for_game(slug: Mine, team: str, body: schemas.GameRequest):
    return change(slug, act.ask_for_game, team, body.site)


@router.delete("/careers/{slug}/next-schedule/{team}")
def call_off_game(slug: Mine, team: str):
    return change(slug, act.call_off_game, team)


# ---------------------------
# Recruiting and NIL
# ---------------------------

@router.put("/careers/{slug}/recruiting/automatic")
def auto_recruiting(slug: Mine, body: schemas.OnOff):
    return change(slug, act.auto_recruiting, body.on)


@router.patch("/careers/{slug}/recruiting/plan")
def recruiting_plan(slug: Mine, body: schemas.RecruitingPlan):
    return change(slug, act.recruiting_plan, body)


@router.delete("/careers/{slug}/recruiting/plan")
def clear_plan(slug: Mine, years_out: YearsOut = 0):
    def clear(c):
        c.set_recruiting_plan({}, years_out)
        return act.say("The plan is empty.")
    return change(slug, clear)


@router.post("/careers/{slug}/recruiting/staff-plan")
def staff_plan(slug: Mine, body: schemas.YearsOut):
    return change(slug, act.staff_plan, body.years_out)


@router.post("/careers/{slug}/recruiting/scout")
def scout(slug: Mine, body: schemas.Scout):
    return change(slug, act.scout, body)


@router.post("/careers/{slug}/recruiting/staff-scouting")
def staff_scouting(slug: Mine, body: schemas.YearsOut):
    return change(slug, act.staff_scouting, body.years_out)


@router.delete("/careers/{slug}/recruiting/verbals/{recruit}")
def drop_verbal(slug: Mine, recruit: str, years_out: YearsOut = 1):
    return change(slug, act.drop_verbal, recruit, years_out)


@router.patch("/careers/{slug}/recruiting/offers")
def offers(slug: Mine, body: schemas.Offers):
    return change(slug, act.offers, body)


@router.delete("/careers/{slug}/recruiting/offers")
def clear_offers(slug: Mine):
    return change(slug, act.clear_offers)


@router.put("/careers/{slug}/nil/offers/{recruit}")
def nil_offer(slug: Mine, recruit: str, body: schemas.NilOffer):
    return change(slug, act.nil_offer, recruit, body.amount)


@router.put("/careers/{slug}/nil/deals")
def retention(slug: Mine, body: schemas.Deals):
    return change(slug, act.retention, body.deals)


# ---------------------------
# Settings
# ---------------------------

@router.patch("/careers/{slug}/settings/options")
def set_options(slug: Mine, body: schemas.Options):
    return change(slug, act.options, body.model_dump(exclude_unset=True))


@router.put("/careers/{slug}/settings/names")
def set_names(slug: Mine, body: schemas.Names):
    return change(slug, act.names, body.names)


@router.put("/careers/{slug}/settings/hide-ratings")
def hide_ratings(slug: Mine, body: schemas.OnOff):
    return change(slug, act.hide_ratings, body.on)


@router.put("/careers/{slug}/settings/volatility")
def set_volatility(slug: Mine, body: schemas.Volatility):
    return change(slug, act.volatility, body.volatility)


@router.put("/careers/{slug}/settings/opponents")
def set_opponents(slug: Mine, body: schemas.Opponents):
    return change(slug, act.opponents, body)


@router.put("/careers/{slug}/settings/opponents/{who}")
def set_extra(slug: Mine, who: str, body: schemas.OpponentExtra):
    return change(slug, act.opponent_extra, who, body)


@router.delete("/careers/{slug}/settings/opponents")
def clear_extras(slug: Mine):
    return change(slug, act.clear_extras)


# ---------------------------
# Analytics Lab
# ---------------------------

@router.get("/lab/kinds")
def lab_kinds():
    """The files the lab can read."""
    return reply(lab_views.file_kinds())


@router.get("/lab/examples/{kind}")
def lab_example(kind: str):
    if kind not in formats.KINDS:
        raise HTTPException(404, "There is no such kind of file.")
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows(formats.KINDS[kind]["example"])
    return download(text.getvalue().encode(), f"example_{kind}.csv", "text/csv")


@router.get("/lab/datasets")
def saved_datasets(owner: Owner):
    return reply(datasets.saved(owner))


@router.post("/lab/datasets")
def new_dataset(body: schemas.DatasetName, owner: Owner):
    return reply({"slug": datasets.do(owner, store.create, body.name)})


@router.get("/lab/datasets/{slug}")
def dataset(slug: Mine):
    return reply(datasets.page(slug))


@router.patch("/lab/datasets/{slug}")
def rename_dataset(slug: Mine, body: schemas.DatasetName):
    datasets.do(slug.owner, store.rename, slug.slug, body.name)
    return reply(datasets.page(slug))


@router.delete("/lab/datasets/{slug}")
def delete_dataset(slug: Mine):
    datasets.do(slug.owner, store.delete, slug.slug)
    return reply(datasets.saved(slug.owner))


@router.post("/lab/datasets/{slug}/files")
async def add_to_dataset(slug: Mine, request: Request, name: str = ""):
    raw = await upload(request)
    await run_in_threadpool(datasets.add, slug, raw, name, UPLOADS_PER_USER)
    return reply(await run_in_threadpool(datasets.page, slug))


@router.patch("/lab/datasets/{slug}/files/{file_id}")
def change_file(slug: Mine, file_id: str, body: schemas.DatasetFile):
    datasets.do(slug.owner, store.change, slug.slug, file_id, body.kind, body.columns, body.options)
    return reply(datasets.page(slug))


@router.delete("/lab/datasets/{slug}/files/{file_id}")
def remove_file(slug: Mine, file_id: str):
    datasets.do(slug.owner, store.remove, slug.slug, file_id)
    return reply(datasets.page(slug))


@router.get("/lab/datasets/{slug}/export")
def export_dataset(slug: Mine, team: str = ""):
    d = datasets.look(slug, lambda x: x.dynasty(team))
    return download(dynasty.export(d), "dynasty.json", "application/json")


@router.post("/lab/datasets/{slug}/lab/{tab}")
def dataset_lab(slug: Mine, tab: str, q: schemas.LabQuery):
    return reply(datasets.look(slug, lambda x: lab_views.build(tab, x, q.model_copy(update={"scheme": None}))))


@router.get("/careers/{slug}/lab/export")
def export_dynasty(slug: Mine, team: str = ""):
    d = careers.entry(slug, lambda e: lab_views.of_career(e).dynasty(team))
    return download(dynasty.export(d), f"{d['team']}_dynasty.json", "application/json")


@router.post("/careers/{slug}/lab/{tab}")
def career_lab(slug: Mine, tab: str, q: schemas.LabQuery):
    """A POST only because the question is long. Nothing changes."""
    def look(entry):
        c = entry.career
        knows = tab == "opponent" and c.engine_mode != "simple" and q.opponent in c.season.teams
        return lab_views.build(tab, lab_views.of_career(entry), q.model_copy(update={"scheme": show.runs(c, q.opponent) if knows else None}))
    return reply(careers.entry(slug, look))


@router.get("/playbook")
def playbook():
    return games.playbook()
