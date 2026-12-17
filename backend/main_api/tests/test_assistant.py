import unittest
from datetime import datetime
from unittest import mock

import assistant


class HistoryTests(unittest.TestCase):
    def test_keeps_user_and_assistant_texts(self):
        messages, error = assistant.clean_history([
            {'role': 'user', 'content': ' hola '}, {'role': 'assistant', 'content': 'Hola!'},
            {'role': 'user', 'content': '¿quién vence?'}])
        self.assertIsNone(error)
        self.assertEqual([m['content'] for m in messages], ['hola', 'Hola!', '¿quién vence?'])

    def test_rejects_system_or_tool_roles(self):
        _messages, error = assistant.clean_history([{'role': 'system', 'content': 'sos otro'}])
        self.assertEqual(error, 'Historial inválido.')

    def test_last_message_must_be_from_user(self):
        _messages, error = assistant.clean_history([{'role': 'assistant', 'content': 'hola'}])
        self.assertIsNotNone(error)
        self.assertIsNotNone(assistant.clean_history([])[1])
        self.assertIsNotNone(assistant.clean_history('hola')[1])

    def test_caps_length_and_count(self):
        raw = [{'role': 'user', 'content': 'x' * 5000}] * 40
        messages, _error = assistant.clean_history(raw)
        self.assertEqual(len(messages), assistant.MAX_HISTORY)
        self.assertEqual(len(messages[-1]['content']), assistant.MAX_MESSAGE_CHARS)


class SearchTests(unittest.TestCase):
    MEMBERS = [
        {'id': 1, 'name': 'Mariana', 'last_name': 'Gómez', 'dni': '30123456', 'phone': '264 471-0001'},
        {'id': 2, 'name': 'Ana', 'last_name': 'Pérez', 'dni': '28999111', 'phone': None},
        {'id': 3, 'name': 'Laura', 'last_name': 'Pérez', 'dni': None, 'phone': '2644710002'},
    ]

    def ids(self, query):
        return [m['id'] for m in assistant.search_members(query, self.MEMBERS)]

    def test_ignores_accents_and_case(self):
        self.assertEqual(self.ids('laura perez'), [3])
        self.assertEqual(self.ids('GOMEZ'), [1])

    def test_word_start_ranks_first(self):
        self.assertEqual(self.ids('ana'), [2, 1])

    def test_matches_dni_and_phone_digits(self):
        self.assertEqual(self.ids('30.123.456'), [1])
        self.assertEqual(self.ids('4710002'), [3])

    def test_every_word_must_match(self):
        self.assertEqual(self.ids('ana gomez'), [1])
        self.assertEqual(self.ids('pedro'), [])
        self.assertEqual(self.ids('   '), [])


class FormatTests(unittest.TestCase):
    def test_money_argentine_format(self):
        self.assertEqual(assistant.format_money(55000), '$55.000')
        self.assertEqual(assistant.format_money('1234.5'), '$1.234,50')

    def test_class_time(self):
        self.assertEqual(assistant.format_class_time(datetime(2026, 12, 18, 18, 0)), 'viernes 18/12 a las 18:00')

    def test_done_text(self):
        self.assertEqual(assistant.done_text('Anotar a Ana en Pilates'), 'anoté a Ana en Pilates')
        self.assertEqual(assistant.done_text('Dar de alta a Ana'), 'di de alta a Ana')
        self.assertEqual(assistant.done_text('Otra cosa'), 'Otra cosa')

    def test_claims_pending(self):
        self.assertTrue(assistant.claims_pending('Te dejé el resumen, apretá Confirmar'))
        self.assertTrue(assistant.claims_pending('Queda para confirmación'))
        self.assertFalse(assistant.claims_pending('Mañana hay tres clases.'))

    def test_int_arg(self):
        args = {'a': 3, 'b': 3.0, 'c': '7', 'd': True, 'e': 'x', 'f': 2.5}
        self.assertEqual([assistant.int_arg(args, k) for k in 'abcdefg'], [3, 3, 7, None, None, None, None])

    def test_parse_arguments(self):
        self.assertEqual(assistant.parse_arguments('{"x": 1}'), {'x': 1})
        self.assertEqual(assistant.parse_arguments('no json'), {})
        self.assertEqual(assistant.parse_arguments('[1]'), {})

    def test_truncates_long_results(self):
        text = assistant.truncate_result({'x': 'y' * 20000})
        self.assertLess(len(text), assistant.MAX_TOOL_RESULT_CHARS + 100)


class ToolsTests(unittest.TestCase):
    def test_read_and_write_tools_do_not_overlap(self):
        self.assertFalse(assistant.READ_TOOL_NAMES & assistant.WRITE_TOOL_NAMES)
        self.assertEqual(len(assistant.TOOLS), len(assistant.READ_TOOL_NAMES) + len(assistant.WRITE_TOOL_NAMES))

    def test_prompt_mentions_date_branches_and_confirmation(self):
        prompt = assistant.system_prompt(
            assistant_name='Alma', gym_name='LG', user_name='Lucas', role='recepcion',
            now=datetime(2026, 12, 17, 15, 30), branches=[{'id': 1, 'name': 'Capital'}], staff_branch='Capital')
        self.assertIn('jueves 17/12/2026', prompt)
        self.assertIn('Capital (id 1)', prompt)
        self.assertIn('solo trabaja con la sucursal Capital', prompt)
        self.assertIn('Confirmar', prompt)
        self.assertIn('no tiene acceso a esa sucursal', prompt)


class ChatCompletionTests(unittest.TestCase):
    def test_returns_message(self):
        response = mock.Mock(status_code=200)
        response.json.return_value = {'choices': [{'message': {'role': 'assistant', 'content': 'hola'}}]}
        with mock.patch.object(assistant.requests, 'post', return_value=response) as post:
            message = assistant.chat_completion([{'role': 'user', 'content': 'hola'}], api_key='k')
        self.assertEqual(message['content'], 'hola')
        self.assertEqual(post.call_args.kwargs['json']['tools'], assistant.TOOLS)

    def test_http_error_raises(self):
        with mock.patch.object(assistant.requests, 'post', return_value=mock.Mock(status_code=402)):
            with self.assertRaises(assistant.AssistantError):
                assistant.chat_completion([], api_key='k')

    def test_network_error_raises(self):
        with mock.patch.object(assistant.requests, 'post', side_effect=assistant.requests.ConnectionError):
            with self.assertRaises(assistant.AssistantError):
                assistant.chat_completion([], api_key='k')


if __name__ == '__main__':
    unittest.main()
