"""
Ollama Client for JobShield AI.

Supports local/native Ollama servers and hosted Ollama's OpenAI-compatible API.
"""

import requests
import os
from typing import Dict, Any, List, Optional

class OllamaClient:
    def __init__(self, base_url: Optional[str] = None, model_name: Optional[str] = None):
        self.base_url = (
            base_url or os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434"
        ).rstrip("/")
        self.model_name = model_name or os.getenv("OLLAMA_MODEL") or "llama3.2:latest"
        self.api_key = os.getenv("OLLAMA_API_KEY", "").strip()
        self.timeout = 60.0

    def _is_openai_compatible(self) -> bool:
        return self.base_url.endswith("/v1") or "ollama.com" in self.base_url

    def _auth_headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def is_available(self) -> bool:
        """Checks if the configured Ollama service is reachable."""
        try:
            if self._is_openai_compatible():
                url = f"{self.base_url}/models"
                if self.base_url.endswith("/api"):
                    url = f"{self.base_url}/tags"
                headers = self._auth_headers()
            else:
                url = f"{self.base_url}/api/tags"
                headers = {"Accept": "application/json"}
            resp = requests.get(url, headers=headers, timeout=1.5)
            return resp.status_code == 200
        except Exception:
            return False

    def list_models(self) -> List[str]:
        """Returns names of available Ollama models."""
        try:
            if self._is_openai_compatible():
                resp = requests.get(
                    f"{self.base_url}/models",
                    headers=self._auth_headers(),
                    timeout=1.5,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    return [model["id"] for model in data.get("data", []) if model.get("id")]
            resp = requests.get(
                f"{self.base_url}/api/tags",
                headers={"Accept": "application/json"},
                timeout=1.5,
            )
            if resp.status_code == 200:
                data = resp.json()
                return [m["name"] for m in data.get("models", [])]
        except Exception:
            pass
        return []

    def generate_explanation(
        self,
        job_title: str,
        company: str,
        risk_score: int,
        risk_level: str,
        warnings: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Requests an explanation from Ollama.
        Guarantees that Ollama output is purely supplementary and never alters scores.
        """
        if not self.is_available():
            return {
                "available": False,
                "text": "Ollama is unavailable. Showing standard rule-based explanations.",
                "source": "Predefined Template"
            }

        warning_list_str = "\n".join([f"- {w['title']}: {w['explanation']}" for w in warnings])
        if not warning_list_str:
            warning_list_str = "No severe red flags detected."

        prompt = (
            f"You are a cybersecurity expert analyzing a job posting.\n"
            f"Job Title: {job_title}\n"
            f"Company: {company or 'Not specified'}\n"
            f"Evaluated Risk Level: {risk_level} (Score: {risk_score}/100)\n"
            f"Detected Red Flags:\n{warning_list_str}\n\n"
            f"Provide a concise 3-4 sentence explanation for a job seeker on why this job is "
            f"classified as {risk_level} and 2 direct safety recommendations. Do not mention other scores."
        )

        try:
            if self._is_openai_compatible():
                payload = {
                    "model": self.model_name,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "temperature": 0.2,
                    "max_tokens": 150,
                }
                resp = requests.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=self._auth_headers(),
                    timeout=self.timeout,
                )
                if resp.status_code == 200:
                    choices = resp.json().get("choices", [])
                    if choices:
                        result = str(choices[0].get("message", {}).get("content", "")).strip()
                        if result:
                            return {
                                "available": True,
                                "text": result,
                                "source": f"Ollama ({self.model_name})",
                            }
            else:
                payload = {
                    "model": self.model_name,
                    "prompt": prompt,
                    "stream": False,
                    "think": False,
                    "options": {
                        "temperature": 0.2,
                        "num_predict": 150
                    }
                }
                resp = requests.post(
                    f"{self.base_url}/api/generate",
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=self.timeout,
                )
                if resp.status_code == 200:
                    result = resp.json().get("response", "").strip()
                    if result:
                        return {
                            "available": True,
                            "text": result,
                            "source": f"Ollama ({self.model_name})"
                        }
        except Exception as e:
            # Graceful fallback on network timeout or model failure
            pass

        return {
            "available": False,
            "text": "Ollama query timed out or model unavailable. Displaying deterministic guidance.",
            "source": "Predefined Fallback"
        }

