"""The Gleitzeit layer can be defined: every @gz.task and @gz.workflow of the
workflow modules passes Gleitzeit's definition checks (a task only uses its
arguments and imported modules) - without a server."""


def test_the_workflow_modules_import():
    import planspiel.branch  # noqa: F401
    import planspiel.experiment  # noqa: F401
    import planspiel.workflow  # noqa: F401
