"""The environment protocol: the versioned contract between an agent and the environment it plays
in. This is the environment's definition; an agent does not import it. Three tools
(look, act, cancel), the task sheet read at connect, and the notices the environment pushes.

- base: the version, absent fields, the environment's errors, the episode's end
- sheet: the task sheet
- look: the look request and the frame packet
- act: the action vocabulary, the submission, receipts, results, cancelling
- schema: the messages by name and their JSON Schema
"""
