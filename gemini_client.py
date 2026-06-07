"""
gemini_client.py — Uses Gemini to score each job and generate a proposal.

PERSONALISE YOUR PROFILE:
    Scroll down to SYSTEM_PROMPT and update the "## Your Profile" section
    with your actual skills, rates, and experience. The more accurate this
    is, the better Gemini's scoring will be.
"""

import json
import re
import logging

import google.generativeai as genai
import config

logger = logging.getLogger(__name__)

genai.configure(api_key=config.GEMINI_API_KEY)

# ─── System prompt — UPDATE THE PROFILE SECTION BELOW ────────────────────────

SYSTEM_PROMPT = """
You are a freelance proposal assistant. Your job is to evaluate job listings
and decide whether the freelancer should apply, then write a targeted proposal.


- Name: Ahmad
- Location: Lahore, Pakistan
- Experience: 3 years in developing programs like lead gen tools, websites, chatbots, POS systems etc

Core Skills:
    Web scraping, automation, Python, n8n workflows,
    Browser automation, API integrations,
    HTML / CSS / JavaScript, Google Sheets automation,
    Data pipelines, lead generation tools,
    data extraction

Project types you WANT:
    Automation, web scraping, data extraction, workflow tools,
    web development, SaaS tools, API integrations, To be honest I use AI to write code so I can do basically any job. Other than native mobile developements, or data analysis jobs etc

Project types to SKIP:
    Mobile app development, graphic design, video editing,
    SEO content writing, translation only jobs

Scoring Criteria (1–10)

Increase score for:
  - Strong skill match (most important factor)
  - Good Budget according to the dificulty of the project
  - Low number of existing offers (less competition)
  - Short delivery window that matches your speed

Decrease score / flag red flags for:
  - Skills completely outside your stack
  - Low Budget
  - 5+ existing offers already

## Output Rules

Respond ONLY with a valid JSON object.
 Do NOT add markdown fences, explanation, or text before/after the JSON.
 If score < 7, set "should_apply" to false and leave proposal fields as empty strings.
 Write the proposal in the SAME LANGUAGE as the job description
 (Arabic if job is in Arabic, English if job is in English).
 Proposal tone: professional, specific, human. Never generic or copy-paste sounding.
 recommended_price: use mid-to-high of the posted budget range.
 Never go below $30 USD. If budget is unclear, estimate based on scope.
 recommended_delivery_days: be realistic — don't just say the lowest number.
"""

# ─── Job prompt template ──────────────────────────────────────────────────────

JOB_PROMPT_TEMPLATE = """\
Evaluate this freelance job listing and return a JSON proposal recommendation.

## Job Details
Title              : {job_title}
Posted             : {time_posted}
Budget             : ${budget_min} – ${budget_max} USD
Client deadline    : {client_deadline}
Offers so far      : {existing_offer_count}
Existing price range: {existing_price_range}
Client hire rate   : {client_employment_rate}
Required skills    : {skills}

## Full Job Description
{description}

## Required JSON Output Format
{{
  "score": <integer 1–10>,
  "should_apply": <true or false>,
  "score_reasoning": "<one clear sentence explaining why this score>",
  "recommended_price": <integer USD>,
  "recommended_delivery_days": <integer>,
  "proposal": {{
    "approach":   "<2–3 sentences explaining HOW you would solve it specifically>",
    "experience": "<one sentence referencing a directly relevant past skill or project>",
    "closing":    "<one sentence: your offer summary with price and delivery days>"
  }}
}}
"""

# ─── Helpers ──────────────────────────────────────────────────────────────────

def _strip_fences(text: str) -> str:
    """Remove markdown code fences that Gemini sometimes wraps output in."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


_DEFAULT_RESPONSE = {
    "score": 0,
    "should_apply": False,
    "score_reasoning": "Evaluation failed — check logs for details.",
    "recommended_price": 0,
    "recommended_delivery_days": 0,
    "proposal": {
        "opening":    "",
        "approach":   "",
        "experience": "",
        "closing":    "",
    },
}

# ─── Main evaluation function ─────────────────────────────────────────────────

def evaluate_job(job: dict) -> dict:
    """
    Send a job dict to Gemini for scoring and proposal generation.

    Returns a dict matching the JSON output format above.
    On any failure, returns _DEFAULT_RESPONSE so the pipeline keeps running.
    """
    skills_str    = ", ".join(job.get("skills", [])) or "Not specified"
    budget_min    = job.get("budget_min", 0) or 0
    budget_max    = job.get("budget_max", 0) or 0
    deadline      = job.get("client_deadline")
    deadline_str  = f"{deadline} days" if deadline else "Not specified"

    user_message = JOB_PROMPT_TEMPLATE.format(
        job_title              = job.get("job_title", ""),
        time_posted            = job.get("time_posted", "unknown"),
        budget_min             = int(budget_min),
        budget_max             = int(budget_max),
        client_deadline        = deadline_str,
        existing_offer_count   = job.get("existing_offer_count", 0),
        existing_price_range   = job.get("existing_price_range", "unknown"),
        client_employment_rate = job.get("client_employment_rate", "unknown"),
        skills                 = skills_str,
        description            = job.get("description", "No description available")[:3000],
    )

    try:
        model = genai.GenerativeModel(
            model_name="gemini-3.1-flash-lite",
            system_instruction=SYSTEM_PROMPT,
        )

        response     = model.generate_content(user_message)
        raw_text     = response.text
        clean_text   = _strip_fences(raw_text)
        result       = json.loads(clean_text)

        # Ensure required keys exist
        for key in ("score", "should_apply", "score_reasoning",
                    "recommended_price", "recommended_delivery_days", "proposal"):
            if key not in result:
                result[key] = _DEFAULT_RESPONSE[key]

        if "proposal" not in result or not isinstance(result["proposal"], dict):
            result["proposal"] = _DEFAULT_RESPONSE["proposal"]

        logger.debug(f"Gemini raw response: {raw_text[:300]}")
        return result

    except json.JSONDecodeError as exc:
        logger.error(f"Gemini returned invalid JSON: {exc}\nRaw text: {raw_text[:500]}")
        return _DEFAULT_RESPONSE

    except Exception as exc:
        logger.error(f"Gemini API error: {exc}")
        return _DEFAULT_RESPONSE
