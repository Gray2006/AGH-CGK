"""Optional EvoDRL-style governed distillation: verified teacher pool -> student adapter."""

from .compiler import DistillationPlan, TeacherPoolCompiler

__all__ = ["DistillationPlan", "TeacherPoolCompiler"]
