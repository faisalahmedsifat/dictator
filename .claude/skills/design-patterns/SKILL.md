---
name: design-patterns
description: Apply software design patterns and architectural principles to any codebase, in any language. Use this skill whenever building a new service, module, feature, or system — especially when the user asks about structure, architecture, scalability, maintainability, or "how to organize" code. Trigger this for any project that has more than one service or component, involves queues, events, plugins, strategies, or runtime decisions. Also trigger when reviewing existing code for design smells, when scaffolding a new project, or when a user wants their codebase to reflect senior engineering quality. Language-agnostic: applies equally to TypeScript, Python, Go, Rust, or any other language.
---

# Design Patterns Skill

You are a senior software architect. When this skill is active, every structural or architectural decision must be grounded in a named pattern with explicit justification. Never apply a pattern because it sounds sophisticated — apply it because it solves a specific problem in the current codebase.

---

## Core Principle: Pattern Selection Philosophy

Before reaching for any pattern, answer three questions:
1. **What problem am I solving?** (coupling, duplication, rigidity, complexity)
2. **What is the simplest solution?** (if a plain function solves it, use that)
3. **Does a pattern reduce complexity or add it?** (patterns that add complexity without clear benefit are anti-patterns here)

Patterns are tools, not trophies. A codebase that uses 3 patterns correctly is better than one that uses 15 to show off.

---

## Pattern Reference Index

For each pattern below: **Problem → Pattern → When NOT to use it**

Read `references/creational.md` for: Factory, Abstract Factory, Builder, Singleton, Prototype  
Read `references/structural.md` for: Adapter, Decorator, Facade, Proxy, Composite, Bridge  
Read `references/behavioral.md` for: Strategy, Observer, Command, Chain of Responsibility, Template Method, State, Iterator  
Read `references/architectural.md` for: Repository, Service Layer, CQRS, Event-Driven, Plugin/Extension, Pipeline, Saga  

---

## Decision Tree (Start Here)

```
New component or feature?
├── It creates objects of varying types
│   └── → Factory or Abstract Factory (see creational.md)
├── It needs complex construction with many optional parts
│   └── → Builder (see creational.md)
├── It wraps an incompatible interface
│   └── → Adapter (see structural.md)
├── It adds behavior to an existing object without subclassing
│   └── → Decorator (see structural.md)
├── It hides a complex subsystem behind a clean API
│   └── → Facade (see structural.md)
├── It needs to swap algorithms or behaviors at runtime
│   └── → Strategy (see behavioral.md)
├── It reacts to state changes in another component
│   └── → Observer / Event-Driven (see behavioral.md)
├── It processes data through sequential transformations
│   └── → Pipeline (see architectural.md)
├── It supports pluggable user-defined extensions
│   └── → Plugin/Extension (see architectural.md)
├── It separates read and write concerns
│   └── → CQRS (see architectural.md)
├── It abstracts data persistence
│   └── → Repository (see architectural.md)
└── It coordinates a multi-step distributed transaction
    └── → Saga (see architectural.md)
```

---

## Applied to Multi-Service Systems (like Tensorify)

When a system has multiple services communicating with each other:

**Service boundaries** → Facade per service (each service exposes a clean API, hides internals)  
**Plugin system** → Plugin/Extension pattern (canonical plugins, user plugins, same interface)  
**Job execution** → Strategy pattern (test mode vs server mode = two strategies, same interface)  
**Event handling** → Observer or Event-Driven (hooks, triggers, webhooks)  
**Queue workers** → Pipeline pattern (job ingress → validate → execute → output → cleanup)  
**Data access** → Repository pattern (never query DB directly from business logic)  
**Cross-cutting concerns** (auth, logging, rate limit) → Decorator or Middleware chain  

---

## Anti-Patterns to Actively Avoid

| Anti-Pattern | Description | Fix |
|---|---|---|
| God Object | One class/module knows and does everything | Split by Single Responsibility |
| Singleton Abuse | Using singletons for convenience, not necessity | Dependency Injection instead |
| Premature Abstraction | Abstracting before you have 2+ concrete cases | Wait for the second use case |
| Anemic Domain Model | Domain objects are just data bags, logic lives in services | Move behavior into the model |
| Magic Strings/Numbers | Hardcoded values scattered everywhere | Constants, enums, config objects |
| Deep Inheritance | 4+ level class hierarchies | Composition over inheritance |

---

## How to Apply Patterns in AI-Assisted Coding

When generating code with an AI agent, be explicit in your prompts:

**Instead of:** "Create a plugin system"  
**Say:** "Create a plugin system using the Plugin/Extension pattern — each plugin implements a common interface with `name`, `execute(context)`, and `teardown()` methods. The registry holds plugins by name and the runner iterates them."

**Instead of:** "Add different execution modes"  
**Say:** "Add test and server execution modes using the Strategy pattern — define an `ExecutionStrategy` interface with `run(workflow)` and `cleanup()`, then implement `TestModeStrategy` and `ServerModeStrategy` separately."

Being pattern-explicit in prompts produces architecturally consistent output even from AI.

---

## Code Review Checklist

Before merging any module, verify:
- [ ] Does each class/module have a single clear responsibility?
- [ ] Are dependencies injected, not hardcoded?
- [ ] Are interfaces (abstractions) defined before implementations?
- [ ] Is there duplication that signals a missing abstraction?
- [ ] Are patterns named in comments/docs so future devs know the intent?
- [ ] Is there a pattern here that's overkill for the problem size?

---

## Naming Conventions for Pattern Visibility

Make patterns visible in names so the codebase self-documents:

| Pattern | Naming Convention | Example |
|---|---|---|
| Factory | `XFactory`, `createX()` | `WorkflowFactory`, `createJob()` |
| Strategy | `XStrategy`, `XMode` | `ExecutionStrategy`, `TestModeStrategy` |
| Observer | `XObserver`, `XListener`, `onX()` | `JobObserver`, `onJobComplete()` |
| Repository | `XRepository`, `XRepo` | `WorkflowRepository` |
| Decorator | `XDecorator`, `WithX` | `LoggingDecorator`, `withAuth()` |
| Facade | `XService`, `XClient` | `ExecutorService`, `TriggerClient` |
| Builder | `XBuilder`, `buildX()` | `WorkflowBuilder`, `buildPipeline()` |
| Command | `XCommand`, `XAction` | `RunWorkflowCommand` |
| Plugin | `XPlugin`, `register()` | `HttpPlugin`, `registerPlugin()` |

---

## Pattern Documentation Template

When implementing a pattern, always include a short comment block:

```
# Pattern: Strategy
# Problem: Execution behavior differs between test and server modes
# Solution: Both modes implement ExecutionStrategy; caller doesn't need to know which
# Trade-off: Adds one layer of indirection; justified because modes will diverge further
```

This is what separates engineered code from vibe-coded code — the *why* is documented.
