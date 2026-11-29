"""Action rules, one module per plan section: routine, indoor, swaps and community.

Each builder looks at the air situation and the household and returns an Action (with its
server-computed impacts) or None when the action does not apply today.
"""
