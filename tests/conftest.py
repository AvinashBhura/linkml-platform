"""Shared test fixtures and configuration."""

from __future__ import annotations

import pytest

# Sample LinkML YAML used across tests
SAMPLE_SCHEMA_V1 = """\
id: https://example.org/test-schema
name: test_schema
description: A test schema for validation and diff testing.

prefixes:
  linkml: https://w3id.org/linkml/

imports:
  - linkml:types

classes:
  Person:
    description: A human being.
    attributes:
      name:
        range: string
        required: true
      age:
        range: integer
      email:
        range: string
"""

SAMPLE_SCHEMA_V2 = """\
id: https://example.org/test-schema
name: test_schema
description: A test schema for validation and diff testing.

prefixes:
  linkml: https://w3id.org/linkml/
  schema: http://schema.org/

imports:
  - linkml:types

classes:
  Person:
    description: A human being with updated fields.
    attributes:
      name:
        range: string
        required: true
      age:
        range: integer
        required: true
      email:
        range: string
        pattern: "^[\\\\w.-]+@[\\\\w.-]+\\\\.\\\\w+$"
      phone:
        range: string

  Organization:
    description: A formal group of people.
    attributes:
      org_name:
        range: string
        required: true
      founded_year:
        range: integer

enums:
  GenderEnum:
    permissible_values:
      male:
      female:
      non_binary:
"""

INVALID_SCHEMA = """\
this is not valid yaml at all: [[[
"""

MINIMAL_SCHEMA = """\
id: https://example.org/minimal
name: minimal
classes:
  Thing:
    attributes:
      id:
        range: string
"""
