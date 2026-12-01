# Agent Exchange

An internal style marketplace for reusable AI skills and agents, with a guided skill studio and a configuration page for an OpenAI compatible model endpoint. The pilot catalog uses synthetic support scenarios.

## Run locally on Windows

Requirements: Node.js 20+ and Python 3.10+.

1. In a terminal, enter this project folder and install the frontend packages:

   ```powershell
   npm install
   ```

2. Start the API in a second terminal:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r server\requirements.txt
   uvicorn server.app:app --host 127.0.0.1 --port 8000
   ```

3. Start the web app in the first terminal:

   ```powershell
   npm run dev
   ```

4. Open http://127.0.0.1:5173. Config lets you enter an OpenAI compatible base URL, model identifier and API key. Save, then run **Test connection** from the machine that can reach the model.

The API key is stored by the backend under the current user's home directory in `.agent-exchange/llm.json` with owner-only file permissions where supported. It is not returned to the browser. The connection test sends one short synthetic prompt to `/chat/completions` and has a 25-second timeout. For remote endpoints the app requires HTTPS. Localhost endpoints may use HTTP. Do not enter credentials inside the endpoint URL.

## Included screens

- Discover, search, filters and curated synthetic skill and agent listings
- Product pages with screenshot-style previews, examples and reviewed metadata
- Skill Studio draft workspace
- Settings for endpoint, model, key, save and connection test
- Downloadable OpenCode skill files and install guidance

The listing examples and team review indicators are illustrative seed content, not actual BNP approvals. The Studio can draft and edit instructions in the demo; Studio sends revision requests to the configured OpenAI-compatible API. In Config, set the revision agent name and system instructions, and optionally override the model with a gateway-exposed agent ID. In Studio, enter the current draft and requested change, then use **Revise with local AI** and review the proposal before applying it. Dark theme is available in the header and is remembered by this browser.

## Build

```powershell
npm run build
```

## Add a product

Open **Discover → Add a product**. Choose Skill or Agent, add a product
name, and select **Save draft**. Open it again from **Studio → My products**.
Write the instructions or import a Markdown file, fill in the store listing,
and optionally add screenshots and examples. **Preview listing** opens the
marketplace detail view. **Download saved package** exports the last saved draft.

Select **Submit for review** when ready. In Studio, switch **Demo account**
to **Reviewer** to open the review queue. Approve and publish the release or
request changes with feedback. Switch back to **Contributor** to act on
feedback or start a new version. Published listings appear in Discover with a
stable product link. The prior release stays live while an update is in review.

The pilot saves its catalog in `~/.agent-exchange/catalog.sqlite3`. Set
`AGENT_EXCHANGE_CATALOG` to use a different file. Demo accounts are intended
for the local pilot. Set `AGENT_EXCHANGE_DEMO_ACCOUNTS=0` to disable demo sign-in.
A shared deployment needs an approved identity provider and role mapping before
enabling contributions or reviews.
