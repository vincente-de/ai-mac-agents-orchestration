from typing import TypedDict
from langgraph.graph import StateGraph, START, END

from models import Task
from agents.supervisor import create_plan
from agents import system_agent, file_agent
from orchestration.gateway import execute


class AgentState(TypedDict):
    request: str
    tasks: list[Task]
    index: int
    results: list[dict]
    error: str
    message: str


def build_graph(session):

    # Supervisor node
    async def supervisor(state: AgentState):

        plan = await create_plan(state["request"])

        return {
            "tasks": plan.tasks,
            "index": 0,
            "message": plan.message
        }

    # Dynamic routing
    def route(state: AgentState):

        if state["error"]:
            return "finish"

        if state["index"] >= len(state["tasks"]):
            return "finish"

        task = state["tasks"][state["index"]]

        return task.agent

    # Common worker execution
    async def run_worker(state, agent, worker):

        task = state["tasks"][state["index"]]

        try:
            action = await worker(task.instruction)

            result = await execute(
                session,
                agent,
                action,
                state["request"]
            )

            return {
                "results": state["results"] + [
                    {
                        "agent": agent,
                        "task": task.instruction,
                        "result": result
                    }
                ],
                "index": state["index"] + 1
            }

        except Exception as exc:
            return {
                "error": str(exc)
            }

    # Worker nodes
    async def system(state):
        return await run_worker(
            state,
            "system",
            system_agent.choose_action
        )

    async def file(state):
        return await run_worker(
            state,
            "file",
            file_agent.choose_action
        )

    graph = StateGraph(AgentState)

    graph.add_node("supervisor", supervisor)
    graph.add_node("system", system)
    graph.add_node("file", file)

    graph.add_edge(START, "supervisor")

    routes = {
        "system": "system",
        "file": "file",
        "finish": END
    }

    graph.add_conditional_edges(
        "supervisor", route, routes
    )

    graph.add_conditional_edges(
        "system", route, routes
    )

    graph.add_conditional_edges(
        "file", route, routes
    )

    return graph.compile()