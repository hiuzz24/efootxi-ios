"""Check a deployed private endpoint and authenticated UDP TURN allocation.

Uses two simulated clients, not the game's native networking implementation.
The private JSON is read locally; neither tokens nor TURN passwords are printed.
"""
import argparse
import base64
import hashlib
import http.client
import json
import os
import secrets
import ssl
import urllib.parse

from test_online_server import encode_request, decode_response

from turn_probe import check_turn, check_tls_relay


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    with open(args.config, encoding='utf-8') as f:
        cfg = json.load(f)
    target = urllib.parse.urlsplit(cfg['server'])
    ids = [2000000000 + secrets.randbelow(500000000) for _ in range(3)]
    sequence = 0

    def call(uid, command, **fields):
        nonlocal sequence
        sequence += 1
        conn = http.client.HTTPSConnection(target.hostname, target.port or 443,
                                          context=ssl._create_unverified_context(), timeout=10)
        try:
            conn.connect()
            pin = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
            if pin != cfg['cert_sha256']:
                raise RuntimeError('Server certificate fingerprint mismatch')
            conn.request('POST', '/pes22/gate/gate_' + command + '.php',
                         encode_request({'msgid': command, 'rqid': sequence, **fields}),
                         {'X-Ziru-Uid': str(uid), 'X-Ziru-Token': cfg['token'], 'X-Ziru-Platform': 'IOS'})
            reply = conn.getresponse()
            if reply.status != 200:
                raise RuntimeError('Unexpected HTTP status ' + str(reply.status))
            result = decode_response(reply.read())
            if result.get('rqid') != sequence:
                raise RuntimeError('Request sequence mismatch')
            return result, reply.getheader('X-Ziru-In-Room')
        finally:
            conn.close()

    evidence = {'server': cfg['server'], 'native_iphone_match_tested': False}
    try:
        room, _ = call(ids[0], 'CMD_CREATEJOIN_ROOM', core_settings={'entry_restriction': 'PASSWORD', 'password': 'smoke'})
        rid = room['room_id']['id']
        preview, state = call(ids[1], 'CMD_GET_ROOM_INFO', room_id={'id': rid}, mode='CUSTOM',
                              event_id=0, user_compe_id=0, is_room_search='YES')
        assert preview['result'] == 'NOERR' and state == 'NO'
        assert preview['room_info']['room_id']['id'] == rid
        assert 'password' not in preview['room_info']['room_core_settings']
        evidence['native_room_lookup_before_join'] = True
        rejected, state = call(ids[1], 'CMD_JOIN_ROOM', room_id=rid, password='incorrect')
        assert rejected['result'] == 'ERR_PASSWD_INCORRECT' and state == 'NO'
        joined, state = call(ids[1], 'CMD_JOIN_ROOM', room_id=rid, password='smoke')
        assert joined['result'] == 'NOERR' and state == 'YES'
        call(ids[0], 'CMD_SET_ROOM_SETTINGS', room_id=rid,
             room_match_settings={'match_env': {'match_time': 10, 'pk': 'YES'}})
        changed, _ = call(ids[1], 'CMD_GET_ROOM_INFO', room_id=rid)
        assert changed['room_info']['room_match_settings']['match_env']['match_time'] == 10
        evidence['native_room_match_settings_applied'] = True
        outsider, _ = call(ids[2], 'CMD_GET_GAME_SESSION', room_id=rid)
        assert outsider['result'] != 'NOERR'
        for uid, side in zip(ids[:2], ['HOME', 'AWAY']):
            call(uid, 'CMD_SET_ROOM_USER_ENTRY_SIDE', entry_side=side)
            call(uid, 'CMD_SET_ROOM_MATCH_READY', address_ipv4={'ip': '198.51.100.1', 'port': 9000})
        info, _ = call(ids[0], 'CMD_GET_ROOM_INFO')
        assert info['room_info']['is_go_match'] == 'YES'
        peers = {x['user_info']['user_id'] for x in info['room_info']['user_list']['room_users']}
        assert peers == {359042717, ids[1]}
        session, _ = call(ids[0], 'CMD_GET_GAME_SESSION')
        assert len(session['ntl_address_list']) == 2
        call(ids[0], 'CMD_SEND_TURN_ADDRESS_DATA', target_user_id=ids[1], address='smoke', address_data_size=5)
        received, _ = call(ids[1], 'CMD_GET_TURN_ADDRESS_DATA')
        assert received['address'] == 'smoke'
        turn, _ = call(ids[0], 'CMD_GET_TURN_SERVER_LIST')
        endpoint = turn['turn_server_list'][0]
        account = turn['turn_account']
        assert all(type(endpoint[key]) is int for key in ['zone', 'port', 'tls_port'])
        cert = base64.b64decode(account['server_certificate'], validate=True)
        assert account['id'] and account['pw'] and 0 < len(cert) <= 2048
        assert len(cert) == account['server_certificate_data_size']
        assert hashlib.sha256(cert).hexdigest() == cfg['cert_sha256']
        evidence['native_turn_response_contract'] = True
        evidence['turn'] = check_turn(endpoint, account)
        evidence['turn_tls'] = check_turn(endpoint, account, 'tls')
        peer_turn, _ = call(ids[1], 'CMD_GET_TURN_SERVER_LIST')
        evidence['turn_relay'] = check_tls_relay(endpoint, account, peer_turn['turn_account'])
        evidence['encrypted_two_client_room_flow'] = True
        evidence['room_access_isolated'] = True
        evidence['certificate_pin_matches'] = True
    finally:
        for uid in ids:
            try:
                call(uid, 'CMD_LEAVE_ROOM')
            except Exception:
                pass
    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(evidence, f, indent=2)
    print(json.dumps(evidence))


if __name__ == '__main__':
    main()
