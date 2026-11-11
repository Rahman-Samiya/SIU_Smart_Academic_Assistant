"""Class routine solver (OR-Tools CP-SAT): problem loading, model, validation and metrics."""
from app.solver.class_routine.model import NoSolution, Solution, solve
from app.solver.class_routine.problem import Assignment, ClassProblem, load_problem
from app.solver.class_routine.validator import Issue, evaluate, find_conflicts, precheck

__all__ = ["Assignment", "ClassProblem", "Issue", "NoSolution", "Solution", "evaluate", "find_conflicts",
           "load_problem", "precheck", "solve"]
