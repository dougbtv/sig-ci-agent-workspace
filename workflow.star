inventory = command(
    name = "inventory",
    run = "./scripts/inventory-report.py",
    emits = ["repositories", "present", "missing", "invalid"],
    emits_files = ["REPORT.md"],
)

validate = command(
    name = "validate",
    run = "./scripts/validate-report.py",
    depends_on = [inventory],
    emits = ["validated", "repositories"],
    emits_files = ["REPORT.md"],
)

workflow(type = "playbook", tasks = [inventory, validate], result = validate)
