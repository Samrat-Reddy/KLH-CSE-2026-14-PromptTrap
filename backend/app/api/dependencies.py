"""Gives route handlers the objects that `app.main` created at startup."""

from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings
from app.db.repository import ConversationRepository
from app.services.chatbot import ChatbotService
from app.services.defense import DefenseEngine
from app.services.evaluation import EvaluationService
from app.services.llm import LLMProvider
from app.services.redteam import ComparisonService, RedTeamService
from app.services.retrieval import RetrievalService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_provider(request: Request) -> LLMProvider:
    return request.app.state.provider


def get_repository(request: Request) -> ConversationRepository:
    return request.app.state.repository


def get_retrieval(request: Request) -> RetrievalService:
    return request.app.state.retrieval


def get_chatbot(request: Request) -> ChatbotService:
    return request.app.state.chatbot


def get_red_team(request: Request) -> RedTeamService:
    return request.app.state.red_team


def get_defense(request: Request) -> DefenseEngine:
    return request.app.state.defense


def get_comparison(request: Request) -> ComparisonService:
    return request.app.state.comparison


def get_evaluation(request: Request) -> EvaluationService:
    return request.app.state.evaluation


SettingsDep = Annotated[Settings, Depends(get_settings)]
ProviderDep = Annotated[LLMProvider, Depends(get_provider)]
RepositoryDep = Annotated[ConversationRepository, Depends(get_repository)]
RetrievalDep = Annotated[RetrievalService, Depends(get_retrieval)]
ChatbotDep = Annotated[ChatbotService, Depends(get_chatbot)]
RedTeamDep = Annotated[RedTeamService, Depends(get_red_team)]
DefenseDep = Annotated[DefenseEngine, Depends(get_defense)]
ComparisonDep = Annotated[ComparisonService, Depends(get_comparison)]
EvaluationDep = Annotated[EvaluationService, Depends(get_evaluation)]
