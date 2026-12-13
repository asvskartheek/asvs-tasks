import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider import agent, profile, stop

request = json.loads(Path("input.json").read_text())
length = request["length"]
n = max(2,round(length / 6))
lexicon = profile().get("pronunciations", {})
prompt = f"""Write an original spoken English explainer. Request {json.dumps(request)}
Length is in seconds. Exactly {n} scenes. Aim for {round(length*2.25)} words TOTAL, about {round(length*2.25/n)} per scene.
Begin with an arresting concrete question or observation. Show one mechanism and a satisfying payoff.
No invented specifics, speculation presented as fact, unverifiable current claims or decorative text.
Use plain English. Avoid proper names unless essential. Spell out numbers in speech.
Each scene needs a short heading (max 28 characters), a line of narration, and a clear illustration of THAT line.
Draw each illustration in a 600 by 500 canvas on deep teal. Use 4-15 shapes in back-to-front order.
Coordinates are integers in [0,600] horizontally and [0,500] vertically. Keep circles inside bounds.
Available colors: gold, mint, coral, white, blue, dark. Allowed shapes as JSON arrays:
["circle",color,cx,cy,radius], ["rect",color,left,top,right,bottom],
["line",color,x1,y1,x2,y2], ["triangle",color,x1,y1,x2,y2,x3,y3].
Use diagrams with strong contrast, substantial shapes and meaningful changes between scenes.
No text in shapes. Example of structure only:
{{"scenes":[{{"heading":"A small light","line":"Something happens here.","art":[["circle","gold",100,150,40]]}}],"names":[]}}
List ALL proper names or terms requiring pronunciation guidance in names (exact spellings present in lines).
If necessary choose from approved names {json.dumps(list(lexicon))}. Avoid unnecessary jargon.
Feedback from previous attempt: {os.getenv("TASK_FEEDBACK","none")}"""
story = agent(prompt)
if not isinstance(story.get("scenes"),list) or not isinstance(story.get("names"),list):
    raise SystemExit("Missing scenes or names")
for name in story["names"]:
    record = lexicon.get(name,{})
    if not record.get("approved") or not record.get("say") or not record.get("source","").startswith("https://"):
        stop("Verify native pronunciation and update the private pronunciation list for " + name)
story = {**request,"scenes":story["scenes"],"names":story["names"]}
Path("story.json").write_text(json.dumps(story,ensure_ascii=False))
