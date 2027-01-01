# Setting up on a new device

Follow this from top to bottom on a new laptop. How the parts work together is in [setup.md](setup.md).

## What git brings, and what it does not

| | In git? | What to do |
|---|---|---|
| Code, documents, notebooks, `CLAUDE.md` | Yes | `git clone` |
| `.env` (passwords and keys) | No | Create it again. Never send it through git or chat. |
| The data (PostgreSQL and lakehouse) | No | Fill it again with `just seed` and `just bronze` |
| Docker images | No | `just up` downloads and builds them |
| `tools/avro-tools.jar` | No | Only needed to read Iceberg manifest files. The command is in `CLAUDE.md`. |

## 1. On the old device

```bash
git status      # nothing important should be left uncommitted
git push
```

## 2. Install the tools

| Tool | macOS | Windows |
|---|---|---|
| Git | `brew install git` | In WSL (Ubuntu): `sudo apt install git` |
| just | `brew install just` | In WSL: `sudo apt install just` |
| Docker Desktop | `brew install --cask docker` | Install it on Windows, and turn on WSL integration in its settings |

- macOS needs [Homebrew](https://brew.sh) first.
- Docker needs about 6 GB of memory and 10 GB of free disk. On macOS: Docker Desktop > Settings > Resources.
- On Windows, run all commands in WSL, git included.

## 3. Get the code

```bash
git clone https://github.com/aakritneupane53/Inventor-Pipeline-Self-Healing-Copilot.git
cd Inventor-Pipeline-Self-Healing-Copilot
git checkout <branch>      # the branch you were working on
```

## 4. Create `.env`

```bash
cp .env.example .env
```

| Variable | What to enter |
|---|---|
| `PG_USER`, `PG_PASSWORD` | Your choice. Set them before the first start: changing them later breaks the login. |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | Your choice. The secret needs at least 8 characters. |
| `JUPYTER_TOKEN` | Your choice. You log in to Jupyter with it. |
| `SCALE` | `1` for 2,000,000 movements, `0.1` for 200,000 |
| `ANTHROPIC_API_KEY` | Leave empty until Milestone 6 |

The values can differ from your other device.

## 5. Start and fill

```bash
just up         # the first time takes a while
just seed       # fills the source database
just bronze     # loads Bronze
```

## 6. Check that it works

| Run | You should see |
|---|---|
| `just ps` | 5 services, all `healthy` |
| `just bronze` (again) | `no new rows` for all 6 tables |
| `just test` | All tests pass |
| `just log` | 6 rows, all `SUCCESS` |
| http://127.0.0.1:8888 | Jupyter opens. Run a notebook in `notebooks/bronze/`: `missing_rows` is 0. |

With `SCALE=1`, the first load adds:

| Table | Rows |
|---|---:|
| stores | 14 |
| suppliers | 83 |
| products | 2,030 |
| stock_movements | 2,007,215 |
| purchase_orders | 30,047 |
| purchase_order_lines | 255,214 |

The generator always creates the same data, so these numbers are the same on every device. To add one more trading day, run `just day` and then `just bronze`.

## Working on two devices

| When | Do |
|---|---|
| Before you start | `git pull` |
| Before you stop | Commit and push |

- Each device has its own data and its own load log. Loading on one does not change the other.
- Do not leave uncommitted work on one device and edit the same files on the other.

## Continue with Claude

Open Claude Code in the project folder and say: **"continue from Start here in CLAUDE.md"**.

## If something goes wrong

| Problem | Fix |
|---|---|
| `just up` stops with `set it in .env` | A value in `.env` is empty |
| Port 5432 is already in use | Another PostgreSQL is running on the laptop. Stop it, then run `just up`. |
| Spark is unhealthy or stops | Give Docker more memory, then run `just up` again |
| `git push` asks for a password | GitHub does not accept your account password. Run `gh auth login` (install `gh` first) or use an SSH key. |

More fixes: [setup.md](setup.md#common-problems).

**Checked on 1 January 2027:** all Docker images and Python packages exist for Intel and Apple Silicon Macs. The project itself has not been run on a Mac yet.
