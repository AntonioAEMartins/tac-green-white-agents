"""
PM Task Handlers - Individual task implementations.

Each task handler is a subclass of PMTaskRunner that implements
the verify_checkpoints() method for task-specific validation.
"""

from typing import Dict, Type
import importlib
import pkgutil
from pathlib import Path


def get_all_task_handlers():
    """
    Discover and return all task handler classes.
    
    Returns:
        Dict[str, Type]: Mapping of task names to handler classes.
    """
    from pm_tasks.base import PMTaskRunner
    
    handlers = {}
    tasks_dir = Path(__file__).parent
    
    # Import all modules in this package
    for module_info in pkgutil.iter_modules([str(tasks_dir)]):
        if module_info.name.startswith("pm_"):
            try:
                module = importlib.import_module(f"pm_tasks.tasks.{module_info.name}")
                
                # Find PMTaskRunner subclasses in the module
                for attr_name in dir(module):
                    attr = getattr(module, attr_name)
                    if (isinstance(attr, type) and 
                        issubclass(attr, PMTaskRunner) and 
                        attr is not PMTaskRunner and
                        hasattr(attr, "TASK_NAME") and
                        attr.TASK_NAME):
                        handlers[attr.TASK_NAME] = attr
            except ImportError as e:
                print(f"Warning: Could not import {module_info.name}: {e}")
    
    return handlers


__all__ = ["get_all_task_handlers"]
