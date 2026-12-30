<h1 align="center">Truman World</h1>

<p align="center"><a href="README.md" lang="zh-Hans">简体中文</a> · <strong>English</strong></p>

<p align="center"><strong>You cut the power to an apartment building. When you step outside, what will the neighbors tell you?</strong></p>

<p align="center">
  <a href="docs/PLAY.md">Windows demo guide</a> ·
  <a href="https://home.gqy20.top/projects/trumanworld/">Try it online</a> ·
  <a href="docs/README.md">Docs</a> ·
  <a href="ROADMAP.md">Roadmap</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

![The in-game menu overlooks a seaside town with homes, shops and offices around a central square](docs/images/ue-town.jpg)

In this seaside town built with Unreal Engine 5, six core residents and up to 24 other locals follow their own schedules. You can stir up a little trouble, then walk down the street and ask what happened.

## One blackout, two notebooks

| 06:15 · Truman meets Emma outside the apartments | 07:10 · You switch to Emma and walk into the café |
|---|---|
| ![Truman presses T to ask Emma a question in Chinese. His notebook shows two entries.](docs/images/ue-talk.jpg) | ![Emma checks her balance and a note shared with her at the café](docs/images/ue-cafe.jpg) |
| **What you saw and what you heard.** Truman investigates the scene, then asks Emma about it. Both notes point to the same blackout. He shares his firsthand account with Emma. | **Same town, different knowledge.** Take control of Emma and open her notebook. Of those two entries, only the account Truman shared is there. |

These screenshots come from a [30-resident test of the standalone client](docs/engineering/INTEGRATION_TESTING.md#可玩小镇-int-019). At 07:15, Emma bought a coffee for ¥1.50. After a restart, the town picked up where it left off at simulation step 17.

You know who turned off the lights. All Truman knows is that they went out.

In *The Truman Show*, the director is still trying to persuade Truman to stay as he stands at the door. Truman has no idea what lies beyond it.

> That’s the price of freedom. What comes next might be no better, but the choice is yours.

If one day Truman chose to stay, would you be as happy for him as you were when he walked out?

## One invitation, three mornings

Two residents agree to meet in the square. Start three copies of the same morning and change how long the square loses power. Do they remember the plan, renegotiate and actually show up?

| No outage | 5-minute outage | 50-minute outage |
|---|---|---|
| 06:15 in the square | 06:20 in the square | 06:25 at the café |

With Python 3.13, uv and GNU Make, run `make backend-install` and then `make town-benchmark-view` from the repository root. Use `make town-benchmark` for JSON. The checks run offline without UE, PostgreSQL or an API key.

Two [controlled 30-resident scenarios](docs/engineering/INTEGRATION_TESTING.md#续谈与营业复议-int-026) test what changes downstream. Does a conversation pick up yesterday’s topic even when the number of turns stays the same? Can a single late customer change the outcome of a vote on café hours? The second test reloads both towns and attempts the same 9 pm counter purchase in each.

[World branches](backend/app/experiments/checkpoint.py) · [Evidence tracking](backend/app/sim/knowledge.py) · [Benchmark](backend/scripts/town_benchmark.py) · [30-resident comparisons and limitations](docs/engineering/INTEGRATION_TESTING.md#跨日四组阶段结果)

## Your first visit

The Windows demo uses Chinese menus and dialogue. Most linked guides are also in Chinese.

Extract the entire Windows demo archive, double-click **TrumanWorld.exe**, and select **开始体验** (Start). To customize your visit, choose **自定义世界** (Custom World), pick 6, 12 or 30 residents, select a role and enter the town. The demo runs offline by default and needs no API key. Switch roles at the top of the screen, press <kbd>P</kbd> to pause, or save and return using the control in the upper right.

- **Director** — Select the seaside apartments and choose **断电 3 步** (Cut power for three steps). Let time advance, then switch to Truman. Open **导演工作台** (Director’s Desk) to change the weather, adjust the speed or inspect the timeline.
- **Truman** — Walk with <kbd>WASD</kbd> and investigate with <kbd>E</kbd>. Select a nearby resident, press <kbd>T</kbd>, type in Chinese and press Enter. Try “明天下午三点一起去咖啡馆喝咖啡吧” (“Let’s meet for coffee tomorrow at three”). Wait for the other person to propose a time, then confirm.
- **Resident** — Take control of someone else from the roster. Open their notebook with <kbd>J</kbd>, select an entry and press <kbd>F</kbd> to follow up, or click to share it. At the café, pick up beans, brew coffee and sit down to drink it. Press <kbd>B</kbd> to buy a cup instead.
- **Observer** — Give control back to the resident and watch life go on. Press <kbd>1</kbd> for an island overview, <kbd>Tab</kbd> to switch people or <kbd>8</kbd> to follow automatically.

[Roles and controls](docs/PLAY.md#身份与按键) · [Save files and backups](docs/PLAY.md#存档与恢复) · [Record a session](docs/operations/UE_HUD_RECORDING.md)

## Another view of the town

The **web director console** lets you create long-running worlds and explore relationships, locations and event timelines. Use it to trace why a resident changed plans.

<details>
<summary>Explore five views of the web console</summary>

![World overview in the web director console](docs/images/world-view.jpg)

| Resident details | Location details |
|---|---|
| ![Resident details](docs/images/agent-detail.png) | ![Location details](docs/images/location-detail.png) |
| **Director interventions** | **Event replay** |
| ![Director interventions](docs/images/director-console.png) | ![Event replay](docs/images/event-timeline.png) |

</details>

<details>
<summary>Choose a UE launch mode for local play, scripted scenes, free camera or live tracking</summary>

| Entry point | What it does |
|---|---|
| `Play.cmd` | Run the full Win64 simulation with four roles and local saves |
| `StartDemo.cmd` | Watch a scripted day unfold |
| `Director.cmd` | Move the camera freely and explore interiors with time frozen |
| `make ue-live` | Start a temporary world with the packaged client and local backend dependencies |
| `make ue-build ue-play` | Build and play on a UE 5.9 development machine with the [town and character assets](docs/operations/TOWN_DEMO.md) |

</details>

## Run from source

<details>
<summary>Start the web console from source</summary>

Install Python 3.13, uv, Node.js 24, pnpm and GNU Make 4.4. Run the following in PowerShell or Bash. Skip either copy command if you already have the corresponding configuration file.

```bash
git clone https://github.com/gqy20/TrumanWorld.git
cd TrumanWorld
cp .env.example .env
cp frontend/.env.local.example frontend/.env.local
make help
make doctor
make install
```

For a first run, you can set both `TRUMANWORLD_AGENT_BACKEND` and `TRUMANWORLD_DIRECTOR_BACKEND` to `heuristic` in `.env`.

- **Local containers** — Start Docker and run `make local-dev`.
- **Existing PostgreSQL or Neon database** — Check `TRUMANWORLD_DATABASE_URL` in `.env` before running `make dev`. This command applies migrations to the selected database.

Open the [web console](http://127.0.0.1:13000), create a `narrative_world` and start it. The backend API is available at `http://127.0.0.1:18080/api`. To list runs from the repository root, use `make cli CLI_ARGS="run list"`.

</details>

## Development and testing

[Development setup](docs/engineering/DEVELOPMENT.md) · [CLI](docs/engineering/CLI.md) · [Architecture](docs/ARCHITECTURE.md) · [Shared contracts](contracts/README.md) · [Contributing](CONTRIBUTING.md)

Run `make test` for backend tests excluding integration tests, frontend Jest tests, and checks for engineering and UE tools. Set up a dedicated PostgreSQL test database before running `make ci`. On a UE development machine, `make acceptance-local` creates a temporary database and verifies the full gameplay flow. See the [testing guide](docs/engineering/DEVELOPMENT.md#测试与-ci).

[MIT License](LICENSE) · [Author’s website](https://home.gqy20.top/) · [Generative Agents](https://github.com/joonspk-research/generative_agents) inspired the memory and planning design. [IssueLab](https://github.com/gqy20/IssueLab) informed the character configuration.

---

<p align="center">
  <em>As you sit in front of your screen watching Truman,<br>
  have you ever wondered what sets you apart from the people in the film who sit in front of their TVs, watching his life unfold day after day?</em>
</p>

<p align="center">
  <em>Could we all be living in some vast version of The Truman Show?</em>
</p>

<p align="center">
  <em>Maybe you’re the Truman of some world. Maybe the people around you are actors. You have no way of knowing.<br>
  Yet the uncertainty, the joy, the sorrow you feel right now are real.</em>
</p>

<p align="center"><strong>You’re watching Truman. You’re also keeping him company.</strong></p>
