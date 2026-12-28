# Spec Delta

## Purpose

Defines how the project greets a person by name, so that user-supplied names always produce a
readable greeting.

## ADDED Requirements

### Requirement: Greeting by name
The system SHALL greet a non-blank name as "Hello, <name>!", with leading and trailing
whitespace removed from the name.

#### Scenario: Ordinary name
- **WHEN** the name is "Ada"
- **THEN** the greeting is "Hello, Ada!"

#### Scenario: Padded name
- **WHEN** the name is "  Ada  "
- **THEN** the greeting is "Hello, Ada!"

### Requirement: Blank name fallback
The system SHALL greet an empty or whitespace-only name as "Hello, friend!".

#### Scenario: Empty name
- **WHEN** the name is ""
- **THEN** the greeting is "Hello, friend!"

#### Scenario: Whitespace-only name
- **WHEN** the name is "   "
- **THEN** the greeting is "Hello, friend!"
