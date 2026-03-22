"""Entry point for AigentKit CLI."""
import sys

from core.agent import Agent


def main():
    """Run interactive CLI loop."""
    try:
        agent = Agent()
    except Exception as e:
        print(f"Failed to initialize Agent: {e}")
        sys.exit(1)

    print("AigentKit ready. Type 'exit' to quit, 'reset' to clear history, 'status' to see agent status.")

    while True:
        try:
            user_input = input("You: ")
        except EOFError:
            print("\nGoodbye!")
            break

        if user_input.lower() == "exit":
            print("Goodbye!")
            break
        elif user_input.lower() == "reset":
            agent.reset()
            print("History cleared.")
        elif user_input.lower() == "status":
            print(agent.status())
        else:
            response = agent.chat(user_input)
            print(f"Agent: {response}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nGoodbye!")
