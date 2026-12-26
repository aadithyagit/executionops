"""
dependencies.py — Simulated service dependency topology and blast-radius analyzer.

Uses NetworkX directed graphs (edge A -> B means "service A depends on service B").
All topology data and blast-radius estimates are SIMULATED for demonstration.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Set

import networkx as nx
import plotly.graph_objects as go


DEFAULT_SERVICES: List[dict] = [
    {"id": "web-frontend", "tier": "edge", "criticality": 0.9},
    {"id": "api-gateway", "tier": "edge", "criticality": 1.0},
    {"id": "auth-service", "tier": "core", "criticality": 0.95},
    {"id": "checkout-api", "tier": "core", "criticality": 0.95},
    {"id": "order-service", "tier": "core", "criticality": 0.90},
    {"id": "payments-service", "tier": "core", "criticality": 0.95},
    {"id": "notification-worker", "tier": "async", "criticality": 0.50},
    {"id": "etl-scheduler", "tier": "data", "criticality": 0.55},
    {"id": "orders-db", "tier": "data", "criticality": 1.0},
    {"id": "auth-db", "tier": "data", "criticality": 0.90},
    {"id": "redis-cache", "tier": "data", "criticality": 0.75},
    {"id": "external-payment-gateway", "tier": "external", "criticality": 0.85},
]

# Edge (u, v): u depends on v
DEFAULT_EDGES: List[tuple[str, str]] = [
    ("web-frontend", "api-gateway"),
    ("api-gateway", "auth-service"),
    ("api-gateway", "checkout-api"),
    ("api-gateway", "order-service"),
    ("auth-service", "auth-db"),
    ("auth-service", "redis-cache"),
    ("checkout-api", "order-service"),
    ("checkout-api", "payments-service"),
    ("checkout-api", "auth-service"),
    ("order-service", "orders-db"),
    ("order-service", "redis-cache"),
    ("payments-service", "orders-db"),
    ("payments-service", "external-payment-gateway"),
    ("payments-service", "notification-worker"),
    ("etl-scheduler", "orders-db"),
    ("notification-worker", "redis-cache"),
]

# Map common free-text app names used in sample incidents to canonical graph nodes
SERVICE_ALIASES: Dict[str, str] = {
    "payment gateway": "payments-service",
    "payments": "payments-service",
    "checkout": "checkout-api",
    "checkout service": "checkout-api",
    "auth": "auth-service",
    "auth service": "auth-service",
    "identity": "auth-service",
    "orders": "order-service",
    "order api": "order-service",
    "api gateway": "api-gateway",
    "gateway": "api-gateway",
    "database": "orders-db",
    "postgres": "orders-db",
    "mysql": "orders-db",
    "redis": "redis-cache",
    "cache": "redis-cache",
    "etl": "etl-scheduler",
    "data pipeline": "etl-scheduler",
    "frontend": "web-frontend",
    "web": "web-frontend",
    "notifications": "notification-worker",
}


@dataclass(frozen=True)
class BlastRadiusReport:
    target_service: str
    severity: str
    upstream_impacted: List[str]    # Services that depend on target (could degrade)
    downstream_dependencies: List[str]  # Services target depends on
    total_affected_count: int
    estimated_blast_radius_pct: float
    is_simulated_estimate: bool = True
    disclaimer: str = (
        "Simulated dependency estimate derived from static topology JSON — "
        "not live distributed trace discovery."
    )


class ServiceTopology:
    """Directed service dependency graph with impact propagation."""

    def __init__(self, services: Optional[List[dict]] = None, edges: Optional[List[tuple[str, str]]] = None):
        self.graph = nx.DiGraph()
        for svc in (services or DEFAULT_SERVICES):
            self.graph.add_node(svc["id"], tier=svc["tier"], criticality=svc["criticality"])
        for src, dst in (edges or DEFAULT_EDGES):
            self.graph.add_edge(src, dst)

    def resolve_service(self, name: str) -> str:
        low = (name or "").strip().lower()
        if low in self.graph.nodes:
            return low
        if low in SERVICE_ALIASES:
            return SERVICE_ALIASES[low]
        for alias, canonical in SERVICE_ALIASES.items():
            if alias in low:
                return canonical
        return low

    def list_services(self) -> List[str]:
        return sorted(self.graph.nodes)

    def are_connected_or_share_dependency(self, svc_a: str, svc_b: str) -> bool:
        a = self.resolve_service(svc_a)
        b = self.resolve_service(svc_b)
        if a not in self.graph or b not in self.graph:
            return False
        if self.graph.has_edge(a, b) or self.graph.has_edge(b, a):
            return True
        deps_a = set(self.graph.successors(a))
        deps_b = set(self.graph.successors(b))
        return bool(deps_a & deps_b)

    def analyze_blast_radius(self, service_name: str, severity: str = "High") -> BlastRadiusReport:
        node = self.resolve_service(service_name)
        if node not in self.graph:
            return BlastRadiusReport(
                target_service=service_name,
                severity=severity,
                upstream_impacted=[],
                downstream_dependencies=[],
                total_affected_count=0,
                estimated_blast_radius_pct=0.0,
            )
        # Upstream callers depend on node (reverse edges / ancestors)
        upstream = sorted(nx.ancestors(self.graph, node))
        # Downstream dependencies are called by node (descendants)
        downstream = sorted(nx.descendants(self.graph, node))

        sev_mult = {"Critical": 1.0, "High": 0.85, "Medium": 0.60, "Low": 0.35}.get(severity, 0.7)
        impacted_set: Set[str] = {node} | set(upstream)
        total_crit = sum(self.graph.nodes[n].get("criticality", 0.5) for n in self.graph.nodes)
        impacted_crit = sum(self.graph.nodes[n].get("criticality", 0.5) for n in impacted_set)
        pct = (impacted_crit / total_crit * 100.0 * sev_mult) if total_crit else 0.0

        return BlastRadiusReport(
            target_service=node,
            severity=severity,
            upstream_impacted=upstream,
            downstream_dependencies=downstream,
            total_affected_count=len(impacted_set),
            estimated_blast_radius_pct=round(min(100.0, pct), 1),
        )

    def build_plotly_figure(self, focus_service: Optional[str] = None, severity: str = "High") -> go.Figure:
        """Render an interactive Plotly dependency graph highlighting blast radius."""
        pos = nx.spring_layout(self.graph, seed=42, k=1.4)
        report = self.analyze_blast_radius(focus_service, severity) if focus_service else None
        target = report.target_service if report else None
        upstream = set(report.upstream_impacted) if report else set()
        downstream = set(report.downstream_dependencies) if report else set()

        edge_x, edge_y = [], []
        for u, v in self.graph.edges():
            x0, y0 = pos[u]
            x1, y1 = pos[v]
            edge_x.extend([x0, x1, None])
            edge_y.extend([y0, y1, None])

        edge_trace = go.Scatter(
            x=edge_x, y=edge_y,
            line=dict(width=1.4, color="#484f58"),
            hoverinfo="none",
            mode="lines",
        )

        node_x, node_y, node_color, node_text, hover_text, sizes = [], [], [], [], [], []
        for n in self.graph.nodes():
            x, y = pos[n]
            node_x.append(x)
            node_y.append(y)
            tier = self.graph.nodes[n].get("tier", "core")
            crit = self.graph.nodes[n].get("criticality", 0.5)
            if n == target:
                color, role = "#f85149", "Target Incident Service"
                sizes.append(30)
            elif n in upstream:
                color, role = "#d29922", "Potentially Impacted (Upstream Caller)"
                sizes.append(24)
            elif n in downstream:
                color, role = "#58a6ff", "Downstream Dependency"
                sizes.append(20)
            else:
                color, role = "#3fb950", "Unimpacted (Simulated)"
                sizes.append(18)
            node_color.append(color)
            node_text.append(n)
            hover_text.append(f"<b>{n}</b><br>Tier: {tier}<br>Criticality: {crit:.2f}<br>Status: {role}")

        node_trace = go.Scatter(
            x=node_x, y=node_y,
            mode="markers+text",
            text=node_text,
            textposition="top center",
            textfont=dict(color="#e6edf3", size=10),
            hovertext=hover_text,
            hoverinfo="text",
            marker=dict(size=sizes, color=node_color, line=dict(width=1.5, color="#0d1117")),
        )

        fig = go.Figure(data=[edge_trace, node_trace])
        fig.update_layout(
            title=dict(
                text=f"Simulated Service Dependency Graph{f' — Blast Radius: {target}' if target else ''}",
                font=dict(color="#e6edf3", size=14),
            ),
            showlegend=False,
            paper_bgcolor="#0d1117",
            plot_bgcolor="#0d1117",
            margin=dict(b=15, l=15, r=15, t=45),
            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            height=440,
        )
        return fig
