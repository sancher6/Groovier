"""The -help command: commands grouped by category, and a detailed page for each command.

Each command describes itself in its @bot.command(...) decorator:
    brief    one line shown in the -help overview
    usage    the arguments, shown after the command name, e.g. '<song or link>'
    help     the full description, shown by -help <command>
    extras   {'category': one of CATEGORIES, 'examples': ['-play lofi beats', ...]}
"""
import discord
from discord.ext import commands

# Categories in the order -help shows them, with a short description of each
CATEGORIES = {
    "🎵 Playback": "Play, pause and skip music",
    "📜 Queue": "See and rearrange what's coming up",
    "💾 Playlists": "Save queues and Spotify playlists to play again later",
    "🔊 Voice": "Bring the bot in and out of your voice channel",
}
# The order commands are listed in, most used first. Commands not here go last.
COMMAND_ORDER = [
    'play', 'pause', 'resume', 'next', 'nowplaying', 'autoplay',
    'queue', 'remove', 'move', 'shuffle', 'clear',
    'playlist_load', 'playlist_save', 'playlist_list', 'playlist_delete',
    'join', 'leave',
]
OTHER_CATEGORY = "❔ Other"
EMBED_COLOR = discord.Color.blurple()


class GroovierHelp(commands.HelpCommand):
    def __init__(self):
        super().__init__(command_attrs={
            'brief': 'Show all commands, or details about one',
            'usage': '[command]',
            'help': (
                "With nothing after it, lists every command by category.\n"
                "Add a command's name to see how to use it, with examples. "
                "Short names work too, so `-help p` is the same as `-help play`."
            ),
            'extras': {'examples': ['-help', '-help play', '-help playlist_save']},
        })

    def usage_line(self, command):
        return f"{self.context.clean_prefix}{command.qualified_name} {command.signature}".strip()

    def aliases_text(self, command):
        return ", ".join(f"`{self.context.clean_prefix}{alias}`" for alias in command.aliases)

    async def send_bot_help(self, mapping):
        prefix = self.context.clean_prefix
        embed = discord.Embed(
            title="🎶 Groovier commands",
            description=(
                f"**Quick start:** join a voice channel and type `{prefix}play <song name or link>`.\n"
                f"Type `{prefix}help <command>` for details and examples, like `{prefix}help play`.\n"
                "Short names are in brackets: `-p` does the same as `-play`."
            ),
            color=EMBED_COLOR,
        )

        grouped = {category: [] for category in CATEGORIES}
        all_commands = await self.filter_commands(self.context.bot.commands)
        all_commands.sort(key=lambda c: (COMMAND_ORDER.index(c.name) if c.name in COMMAND_ORDER else len(COMMAND_ORDER), c.name))
        for command in all_commands:
            if command.name == 'help':
                continue
            grouped.setdefault(command.extras.get('category', OTHER_CATEGORY), []).append(command)

        for category, category_commands in grouped.items():
            if not category_commands:
                continue
            lines = []
            for command in category_commands:
                short = f" ({', '.join(prefix + alias for alias in command.aliases)})" if command.aliases else ""
                lines.append(f"`{prefix}{command.name}`{short} — {command.brief or command.short_doc}")
            description = CATEGORIES.get(category)
            value = (f"*{description}*\n" if description else "") + "\n".join(lines)
            embed.add_field(name=category, value=value, inline=False)

        embed.set_footer(text="Positions in the queue start at 1, as shown by -queue.")
        await self.get_destination().send(embed=embed)

    async def send_command_help(self, command):
        embed = discord.Embed(
            title=f"`{self.usage_line(command)}`",
            description=command.help or command.brief or "No description yet.",
            color=EMBED_COLOR,
        )
        if command.aliases:
            embed.add_field(name="Short names", value=self.aliases_text(command), inline=True)
        if command.extras.get('category'):
            embed.add_field(name="Category", value=command.extras['category'], inline=True)
        examples = command.extras.get('examples')
        if examples:
            embed.add_field(name="Examples", value="\n".join(f"`{example}`" for example in examples), inline=False)
        if command.signature:
            embed.set_footer(text="<like this> is required, [like this] is optional. Leave out the brackets.")
        await self.get_destination().send(embed=embed)

    async def command_callback(self, ctx, /, *, command=None):
        # Let people type "-help -play" as well as "-help play"
        if command:
            command = command.strip().removeprefix(ctx.clean_prefix)
        return await super().command_callback(ctx, command=command)

    def command_not_found(self, string):
        return f"There's no `{self.context.clean_prefix}{string}` command. Type `{self.context.clean_prefix}help` to see them all."

    def subcommand_not_found(self, command, string):
        return self.command_not_found(f"{command.qualified_name} {string}")
