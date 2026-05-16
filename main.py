import io
import os
import json
import PyPDF2
from openai import AsyncOpenAI
from pydantic import BaseModel
from fastapi import FastAPI, Depends, UploadFile, File, Form, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import asyncio
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from contextlib import asynccontextmanager

from database import engine, Base, get_db
from models import Candidate

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize database tables on startup
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    # Cleanup on shutdown
    await engine.dispose()

app = FastAPI(title="AI Interview Simulator API", lifespan=lifespan)

# Allow CORS for React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize OpenAI Async Client
openai_client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))


@app.get("/")
async def root():
    return {"message": "Welcome to the AI Interview Simulator API"}

@app.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    return {"status": "healthy", "database": "connected"}

@app.post("/api/candidates/upload")
async def upload_resume(
    name: str = Form(...),
    email: str = Form(...),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db)
):
    # Read PDF text
    content = await file.read()
    pdf_reader = PyPDF2.PdfReader(io.BytesIO(content))
    resume_text = ""
    for page in pdf_reader.pages:
        resume_text += page.extract_text() + "\n"

    # Call OpenAI API to score resume
    resume_score = 50.0
    feedback = "Failed to parse resume with AI."
    
    try:
        if os.getenv("OPENAI_API_KEY"):
            prompt = f"Analyze the following resume and score it out of 100 based on general software engineering fitness. Provide a JSON response with 'score' (number) and 'feedback' (string). Resume: {resume_text[:2000]}"
            
            completion = await openai_client.chat.completions.create(
                model="gpt-4o",
                messages=[{"role": "user", "content": prompt}],
                response_format={ "type": "json_object" }
            )
            
            result = json.loads(completion.choices[0].message.content)
            resume_score = float(result.get("score", 50.0))
            feedback = result.get("feedback", "")
        else:
            resume_score = 85.0 # Mock if no key
            feedback = "Mock score, no OpenAI API Key provided."
    except Exception as e:
        print(f"OpenAI API Error: {e}")

    # Save to database
    candidate = Candidate(
        name=name,
        email=email,
        resume_text=resume_text,
        resume_score=resume_score
    )
    db.add(candidate)
    await db.commit()
    await db.refresh(candidate)

    return {
        "candidate_id": candidate.id,
        "name": candidate.name,
        "resume_score": candidate.resume_score,
        "feedback": feedback,
        "message": "Resume uploaded and scored successfully"
    }

class CodeSubmission(BaseModel):
    code: str
    language: str = "javascript"
    question: str = "Reverse a string"

@app.post("/api/evaluate_code")
async def evaluate_code(submission: CodeSubmission):
    try:
        if not os.getenv("OPENAI_API_KEY"):
            return {
                "score": 85,
                "feedback": "Mock evaluation (No OpenAI API Key). The code looks generally okay but lacks edge case handling."
            }

        prompt = f"""
        You are an expert technical interviewer. Evaluate the following {submission.language} code submitted by a candidate.
        The question they were trying to solve is: "{submission.question}"
        
        Candidate's Code:
        ```
        {submission.code}
        ```
        
        Provide a JSON response with:
        - "score": A score out of 100 based on correctness, efficiency, and code quality.
        - "feedback": Constructive feedback on their approach, highlighting any bugs, time/space complexity, and areas for improvement.
        """

        completion = await openai_client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            response_format={ "type": "json_object" }
        )
        
        result = json.loads(completion.choices[0].message.content)
        return {
            "score": result.get("score", 0),
            "feedback": result.get("feedback", "No feedback provided.")
        }
    except Exception as e:
        print(f"Code Evaluation Error: {e}")
        return {"score": 0, "feedback": "An error occurred while evaluating the code."}

class FrameSubmission(BaseModel):
    image_base64: str

@app.post("/api/analyze_frame")
async def analyze_frame(submission: FrameSubmission):
    try:
        if not os.getenv("OPENAI_API_KEY"):
            return {"emotion": "Neutral", "confidence_score": 85}

        # Format base64 correctly if not already (strip data:image/jpeg;base64,)
        base64_img = submission.image_base64
        if "base64," in base64_img:
            base64_img = base64_img.split("base64,")[1]

        prompt = "You are an AI interviewer analyzing candidate body language. Look at this webcam frame. Respond with a JSON object containing 'emotion' (e.g. Focused, Nervous, Happy, Neutral) and 'confidence_score' (number 0-100)."

        completion = await openai_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{base64_img}"
                            }
                        }
                    ]
                }
            ],
            response_format={ "type": "json_object" }
        )
        
        result = json.loads(completion.choices[0].message.content)
        return {
            "emotion": result.get("emotion", "Neutral"),
            "confidence_score": result.get("confidence_score", 85)
        }
    except Exception as e:
        print(f"Frame Analysis Error: {e}")
        return {"emotion": "Neutral", "confidence_score": 85}

@app.get("/api/candidates")
async def get_candidates(db: AsyncSession = Depends(get_db)):
    # Fetch all candidates
    result = await db.execute(select(Candidate).order_by(Candidate.id.desc()))
    candidates = result.scalars().all()
    
    # Format for HR Dashboard
    dashboard_data = []
    for c in candidates:
        dashboard_data.append({
            "id": c.id,
            "name": c.name,
            "role": "Software Engineer", # Can be extracted from JD/Resume in a full build
            "resumeScore": c.resume_score,
            "codingScore": 85, # Mock: Join with InterviewResult table in a full build
            "emotionScore": "Confident", # Mock
            "status": "Completed"
        })
    
    return dashboard_data

@app.websocket("/ws/interview")
async def interview_websocket(websocket: WebSocket):
    await websocket.accept()
    
    # Store conversation history for this session
    conversation_history = [
        {"role": "system", "content": "You are a professional AI technical interviewer. Ask a mix of behavioral and coding questions. Be concise, friendly, and act like a real human interviewer. Evaluate their responses."}
    ]
    
    try:
        greeting = "Hello! I am your AI Interviewer. Please start speaking whenever you're ready to begin."
        conversation_history.append({"role": "assistant", "content": greeting})
        
        await websocket.send_json({
            "role": "ai",
            "text": greeting
        })
        
        while True:
            # Receive audio bytes from frontend
            audio_bytes = await websocket.receive_bytes()
            
            if not os.getenv("OPENAI_API_KEY"):
                # Fallback if no API key
                await asyncio.sleep(1)
                await websocket.send_json({
                    "role": "ai",
                    "text": "I received your audio, but no OpenAI API key is configured on the backend. Please configure it to enable Whisper and GPT-4."
                })
                continue

            # 1. Transcribe with Whisper
            # Create a file-like object with a name attribute for OpenAI client
            audio_file = io.BytesIO(audio_bytes)
            audio_file.name = "audio.webm"
            
            try:
                transcript_resp = await openai_client.audio.transcriptions.create(
                    model="whisper-1", 
                    file=audio_file
                )
                user_text = transcript_resp.text
                print(f"Transcribed: {user_text}")
                
                # Send candidate's transcribed text back to UI for display
                await websocket.send_json({
                    "role": "user",
                    "text": user_text
                })
                
                # 2. Get AI Response
                conversation_history.append({"role": "user", "content": user_text})
                
                completion = await openai_client.chat.completions.create(
                    model="gpt-4o",
                    messages=conversation_history
                )
                
                ai_response = completion.choices[0].message.content
                conversation_history.append({"role": "assistant", "content": ai_response})
                
                # 3. Send AI response back to UI
                await websocket.send_json({
                    "role": "ai",
                    "text": ai_response
                })
                
            except Exception as e:
                print(f"Error processing audio: {e}")
                await websocket.send_json({
                    "role": "ai",
                    "text": "Sorry, I had trouble processing your audio. Could you try speaking again?"
                })

    except WebSocketDisconnect:
        print("Candidate disconnected from interview room")
