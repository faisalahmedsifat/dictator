# Creational Patterns

Patterns that deal with **object/instance creation** — abstracting the instantiation process.

---

## Factory Method

**Problem:** You need to create objects, but the exact type isn't known until runtime, or you want subclasses to decide what to instantiate.

**Structure:**
```
interface Creator {
  create(type): Product
}

class ConcreteCreator implements Creator {
  create(type): Product {
    if type == "A" → return ProductA()
    if type == "B" → return ProductB()
  }
}
```

**Real example (Tensorify):** A `PluginFactory` that creates the right plugin instance given a plugin name string from a workflow definition. The workflow runner doesn't know which plugin class to instantiate — the factory does.

**When to use:**
- The type of object to create is determined at runtime
- You want to centralize creation logic (one place to update when you add new types)
- You have 3+ concrete types that share an interface

**When NOT to use:**
- You only have 1-2 concrete types that won't grow — a simple `if/else` is cleaner
- Object creation is trivial (no logic, no config)

---

## Abstract Factory

**Problem:** You need to create *families* of related objects that must be used together, without specifying their concrete classes.

**Structure:**
```
interface UIFactory {
  createButton(): Button
  createModal(): Modal
}

class DarkThemeFactory implements UIFactory { ... }
class LightThemeFactory implements UIFactory { ... }
```

**Real example:** A `CloudProviderFactory` that returns matching `Storage`, `Queue`, and `Compute` implementations for AWS vs GCP — all guaranteed to be compatible with each other.

**When to use:**
- You have multiple families of related objects
- You need to enforce that objects from the same family are used together
- You want to swap entire families at config time (e.g., cloud provider, theme, environment)

**When NOT to use:**
- You only have one family — just use Factory Method
- The families don't need to be enforced as consistent

---

## Builder

**Problem:** Object construction is complex — many optional parameters, multi-step setup, or construction order matters.

**Structure:**
```
class WorkflowBuilder {
  setName(name): this
  addNode(node): this
  setTrigger(trigger): this
  setTimeout(ms): this
  build(): Workflow
}

// Usage:
const wf = new WorkflowBuilder()
  .setName("my-workflow")
  .addNode(httpNode)
  .setTimeout(5000)
  .build()
```

**Real example (Tensorify):** Building a workflow execution context — nodes, connections, environment variables, timeout, mode — all optional or conditional. A Builder avoids a constructor with 8 parameters.

**When to use:**
- Constructor has more than 3-4 parameters
- Many parameters are optional
- Object construction has required ordering/validation
- You want readable, fluent construction syntax

**When NOT to use:**
- Simple objects with 1-2 required fields — just use a constructor or plain object literal
- You're in a language with named arguments (Python kwargs, Go functional options) — those can replace Builder

---

## Singleton

**Problem:** Exactly one instance of a class should exist globally — shared config, connection pool, registry.

**Structure:**
```
class Registry {
  private static instance: Registry
  
  static getInstance(): Registry {
    if (!Registry.instance) Registry.instance = new Registry()
    return Registry.instance
  }
}
```

**When to use:**
- Shared resource that must be consistent (DB connection pool, config, logger)
- Truly one-per-process semantics required

**When NOT to use (this is abused constantly):**
- Just for convenience of global access → use Dependency Injection instead
- In tests — Singletons are nearly impossible to mock/reset between tests
- When you might ever need two instances (you'll regret it)

**Better alternative in most cases:** Pass the shared instance via constructor injection. You get the same "one instance" behavior without the global state trap.

---

## Prototype

**Problem:** Creating a new object is expensive (complex init, DB query, etc.) and you need many similar objects — clone a base instance instead.

**When to use:**
- Object creation is expensive and cloning is cheap
- You need many objects with slight variations on a base

**When NOT to use:**
- Object creation is cheap — just construct normally
- Deep clone semantics are complex (circular refs, shared state) — more trouble than it's worth
