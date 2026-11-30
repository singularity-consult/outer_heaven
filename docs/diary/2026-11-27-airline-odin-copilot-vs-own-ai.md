# Diary: airline safety-AI, "we already have Copilot" vs a dedicated AI solution

An airline customer had an offer from Benny for an AI layer on top of its safety data warehouse and OLAP cube (on-prem). The customer's safety lead pitched the idea internally under the name ODIN. Management answered roughly "looks nice and expensive, but we have Copilot, so we use that for now". The safety lead asked Benny for help comparing Copilot with the offered architecture before a meeting with the COO and the IT manager. This entry covers the analysis, the follow-up questions, and the business-facing decision basis that went to the customer. Work ran 2026-11-27 to 2026-11-30. Project files live in the private command-deck repo (commit `24b5a1f`).

## Step 1: Technical analysis, Copilot vs own app (15 questions)

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "kuben er MOLAP. Svar flg spørgsmål ud fra egen app vs Copilot. Jeg har lagt [the customer contact]s oplæg til ODIN ind som PowerPoint her: [local path to the deck]. Dens mål skal være med i din vurdering. Medtage også viden fra AI Engineerings bogen og opdater din viden med websearch efter behov. 1: Skal jeg stadig bygge en MCP server? [...] 15: Jeg er stadig i tvivl om, hvordan vi laver bedst semantisk mening ud fra friteskt felter. Vær grundig, bliv ved med at iterere ind til du er helt sikker og uddbybende i dine svar. Antag jeg ikke har prøvet AI engineering før. Når du er færdig med dine tanker, bed review-agenten om feedback og second opinion" (questions 2-14 omitted here for length; name and path redacted)
**Interpretation:** answer 15 architecture questions (MCP server, tools, MDX definitions, free-text classification, charts, QA, security, evals, Teams, EU data, Foundry, existing SSAS MCP servers, maintenance, free-text semantics). Hold everything against the customer's ODIN goals and Chip Huyen's book, verify Microsoft facts on the web, then get an independent review.
**Inferred intent:** Benny needs a defensible position before talking to the customer, and wants to learn AI engineering while doing it.

### What I did

I read the deck by unzipping the pptx with Python's `zipfile`; `python-pptx` was not installed. The slides are images, so the speaker notes carried the text, and I opened the slide images to read the mock-up charts.

I read the book distillates for chapters 2, 3, 4, 6 and 10 and the existing eval-principles note.

I fanned out six read-only research agents on Microsoft Learn:
- Copilot licensing and SharePoint/Excel behaviour
- Copilot Studio control points
- SSAS as an AI data source
- Teams, Foundry and EU data
- SSAS MCP servers and free-text methods
- the MCP C# SDK and on-behalf-of auth

I also ran read-only queries against the local copy of the warehouse views.

I wrote `copilot-vs-egen-app.md` in command-deck. Then I asked the `outer_heaven:reviewer` agent for a Gemini second opinion, with names and customer identifiers redacted before sending, and applied the verified findings.

### Why

The customer's management assumes Copilot licences plus data access are enough. The answer had to rest on verified Microsoft documentation and on the customer's own data, not on my priors.

### What worked

- Checking the local data copy overturned two assumptions in the project status.
  - A confidentiality marker that the status called empty does exist, as an evaluation label.
  - The "Event Risk Score" in the customer's demo exists nowhere in the warehouse.
- The research verified the decisive Microsoft facts:
  - The Fabric data agent and Copilot in Power BI cannot use a semantic model live-connected to on-prem SSAS. That means a tool layer must be built whatever the front end is.
  - A "custom engine agent" (own orchestration and model, shown in Teams) is available with plain Copilot Chat licences, according to Microsoft.
- The reviewer verified Gemini's claims itself and rejected one of them (drop the chat agent and use Power BI only). That kept the second opinion useful rather than noisy.

### What didn't work

My first recommendation in the morning, "foundation plus Copilot as front end", had to be withdrawn the same day. My revised claim, "Copilot Studio cannot show numbers verbatim", was also too broad. It holds only for MCP tools. The reviewer found that Microsoft documents "Send specific response" for REST/custom-connector tools. I corrected the document and the meeting arguments.

Gemini covered only two of the four focus areas. It skipped Microsoft licensing facts and eval gaps, so the reviewer checked those itself.

One Edit failed because I quoted a table cell from memory instead of from the file:
`String to replace not found in file. String: | Licens for brugerne | ... | Copilot Chat rækker; I betaler hosting og model | ...`
The file said "rækker ifølge Microsoft". A Grep on the line fixed it.

### What I learned

- In Copilot Studio, MCP tools have a Tools/Resources page instead of Inputs/Completion. Verbatim output therefore needs a REST connector, not MCP.
- Microsoft uses "custom engine agent" for Copilot Studio agents too. Contrasting the term with Copilot Studio is wrong; "pro-code custom engine agent (Agents SDK)" is the precise phrase.
- The EU Data Boundary for Microsoft 365 depends on the tenant's sign-up country (EU/EFTA). A tenant registered outside both falls outside it. This is unverified for this customer.
- Choosing a Teams front end brings back the network work (Azure to on-prem) that a local web app avoids.
- The book's frame held up well:
  - context construction as feature engineering
  - evaluate each component, then the whole
  - drift from silent model updates

### What was tricky

The research agents returned facts that conflicted with each other. One example: a Microsoft page says SharePoint knowledge needs a Microsoft 365 Copilot licence, while another says metered usage is enough. These had to be reported as unclear, not resolved by preference.

### What warrants review

- The custom-engine-agent licence claim (Copilot Chat is enough) comes from one Microsoft prerequisites table and is not tested in a tenant.
- The "about 70 % of the work is the foundation" figure is derived from the original hour estimate, not measured.

### Future work

Several things have to be tested, not looked up:
- ADOMD.NET from .NET 8 against the customer's MOLAP cube
- a custom engine agent used by a basic-licence user
- Adaptive Card charts in the customer's Teams clients
- network reachability from Copilot Studio or a bot to the on-prem service

## Step 2: Follow-up questions and two corrections from Benny

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "3: Jeg synes det lyder meget uflexibelt. I princippet vil man jo gerne ahve en samtale med sin data og jeg kan jo ikke lave præfabrikerede svar til alle mulige brugeres kombinationer af forespørgsler - der må da være andre metoder? [...] 5: Jeg spurgte ikke om beregnngsmodel - mit spørgsmål gik mere på, hvordan man løser de her custom beregninger, som ikke findes i kuben, men som kan bygges af tal fra kuben [...] 10: spørgsmållet var hvis modellen hentede 35 rapporter inde (eks.) for at vurdere en foresprøgsel - ikke DE SAMME 35 rapporter. 11: hvad med meta data på modellen i kuben? ligesom meta i databricks unity cataglog er afgørende for genie AI, kan man løfte noget med bedre mete data i denne løsning, og hvordan?"
**Interpretation:** my earlier answers made "fixed lookups" sound like prefabricated answers, and I misread two questions: custom calculations, and retrieval of different report sets per query.
**Inferred intent:** Benny wants a design that allows a real conversation with data without giving up exact numbers.

### What I did

Before this round I had run two more research agents:
- model lifecycle in Foundry and Copilot Studio, charts in Copilot surfaces, and the Power BI route
- aviation risk scoring: ARMS ERC, the ICAO matrix and the EU ERCS

I then rewrote the core idea: the model fills a structured query object from a governed vocabulary (measures, dimensions, members, periods, operations), and the server compiles it to MDX. I added that as a "precision" section in the analysis. I also answered the reframed questions on derived calculations, retrieval stability and cube metadata (descriptions, translations, perspectives, plus a supplementary catalog).

### Why

"Fixed lookups" is the right principle, but I explained it as a list of answers. Benny pushed back on the rigidity, and he was right about the explanation, not about the principle.

### What worked

The semantic-layer framing answered both "how can it be flexible" and "how do evals stay exact without predicting every query". You test the vocabulary, the compiler, and the language-to-object mapping, not every combination. The Genie and Unity Catalog analogy Benny raised mapped directly onto cube Description properties plus a synonym and example catalog.

### What didn't work

I misread question 5, a custom calculation, as a risk-score methodology, and question 10, different 35 reports, as the same 35 reports. Both had to be answered again. I also opened the reply with an apology-style correction, which was necessary here because the earlier answers had been wrong.

### What I learned

- gpt-4.1 in Foundry retires 2027-04-14, which can fall inside the customer's build window. The model choice in the build plan must be revisited.
- In Copilot Studio, GPT-4.1 and GPT-5 Chat retired 2026-11-12, except for non-US tenants with cross-geo data movement restricted.
- Top-k similarity retrieval is a biased sample. It cannot carry trend statements; counts over stored labels must.

### What was tricky

Benny's questions were compressed and several referred back to my previous answer. Reading them against my own wording, not just the literal question, would have avoided the two misreads.

### What warrants review

The ARMS ERC cell values come from the 2010 ARMS document. The ICAO guidance says the method has had no custodian since then.

### Future work

- Check the cube's existing measure descriptions with one DMV query on production.
- The date dimension in the local copy ends 2026-12-30. Check production before the new year.

## Step 3: Business-facing decision basis, diagrams and mail

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "Som du kan se, er det ikke teknikken, men end porduct, der er vigtigt. >tag al den viden vi har akkummuleret og giv en konkret, simpel oversigt over de løsnings-arkitekturer vi har gennemgået med draw.io diagrammer, bruger gerne azure png i draw.io hvis du kan finde dem. Skriv samtidig simpelt, overkskueligt og forretningsvendt, fordele, risks og trade-offs ved de forskellige løsninger. Min opfattelse er, at COO og IT tænker, at Copilot licenser og adgang til data alene er nok, så det er det vi skal argumentere imod. De forskellige løsningers fordele skal kunne retfædriggøres. Lige nu er vi ikke i tilbudsmodus. Det handelr om at finde ud af hvad der er rigtigt for [the customer]. Giv slutteligt en vurdering af hvilken profil der skal kunne hhv. bygge og drifte de forskellige løsninger. Giv mig tre gennemarbejde bud på et samlet svar til [the customer contact], som jeg kan vælge ud fra." (customer name and contact name redacted)
**Interpretation:** turn the technical analysis into a non-technical comparison with diagrams, argue against "licences plus data is enough", state the staff profiles, and draft three mails.
**Inferred intent:** give the safety lead material he can use with his own management, and keep Benny out of sales mode.

### What I did

- Confirmed via the GitHub API that the draw.io repo ships Microsoft's Azure icon set (`img/lib/azure2/...`): Copilot Studio, Foundry Agent Service, Bot Service, Analysis Services, data gateway and others. No PNG download was needed.
- Wrote a multi-page `.drawio` and exported each page with the draw.io desktop CLI. Then I read the PNGs back and fixed overlapping labels and edges.
- Wrote the decision basis in Danish with:
  - three solutions plus a later "3b" (Foundry agent published to Teams)
  - a comparison table
  - the customer's dependency and cost questions
  - staff profiles
  - a staged recommendation
  - open questions and expected management questions
- Wrote three mail drafts.
- Over several rounds, compressed the comparison into the structure Benny asked for: one block per solution with his seven topics (EU data, policies, self-control, answer quality, staff, run cost, build cost) and a one-line plain-language architecture summary.
- Reviewed Benny's own mail draft and returned a corrected version. Benny sent his mail with the diagrams.
- Committed only my files in command-deck. I staged the one INDEX line through `git hash-object -w` and `git update-index --cacheinfo`, so that other sessions' uncommitted INDEX edits stayed out.

### Why

The customer contact wrote that he does not care which tool runs ODIN, only about trade-offs, risks and cost. The material had to answer that without technical vocabulary.

### What worked

- The built-in Azure icons rendered correctly in draw.io desktop 31.1.8.
- Benny's own topic list made the final comparison readable. My first two compressed versions were not.
- Reviewing his draft surfaced one omission. His previous mail had said the MCP server "writes XMLA queries", which is the design we rejected, and the draft did not correct it. The sent version did.

### What didn't work

My first export loop used a 0-based page index:
`"/c/Program Files/draw.io/draw.io.exe" -x -f png -s 1.5 -p 0 -o odin-arkitektur-1.png odin-arkitekturer.drawio`
which failed with:
`Invalid page index: pages are numbered from 1 (0-based before v27.0.2)`.
The other pages had silently exported shifted by one. I re-exported all four with a 1-based index and named files.

Benny called my first compressed overview "uoverskueligt" (hard to scan). A wide table with eight columns of prose was the wrong form. The second version, short bullets per solution, had the right shape but ignored his listed topics, and he had to point that out.

### What I learned

- draw.io CLI page numbering is 1-based from v27.0.2.
- For a business reader, one block per option with a fixed set of labelled lines works. A cross-tab of options against criteria does not.
- "Foundation" was my own coined term. Benny asked what it meant, which showed it needed a plain definition before it went to the customer.

### What was tricky

- Benny renamed "3b" to "solution 4" in the mail and renamed the PNG himself. That broke the image link in the decision basis, and I fixed it before committing.
- The documents still say "3b", while the customer now knows it as "4".

### What warrants review

- Run costs per solution are not calculated. The decision basis says so openly, but it is the first thing management will ask.
- The exact mail text that was sent is not stored in command-deck.

### Future work

- When the customer answers, check his answers against the four open questions (tenant country, VPN to Azure, origin of the risk score, owner in Safety).
- Rename 3b to solution 4 in the documents.
- Produce the run-cost estimate before the management meeting.
