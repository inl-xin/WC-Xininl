# -*- coding: utf-8 -*-
"""
Uniview NetDEVSDK ctypes structures.
Transcribed from NetDEVSDK.h of NETDEVSDK_Win64_V2.7.0.1_IN (include/NetDEVSDK.h).
Field order/sizes follow the header exactly; BOOL is 4 bytes, enums are INT32.
"""

import ctypes
from ctypes import Structure, c_byte, c_char, c_int16, c_int32, c_int64, c_uint32, c_void_p

BOOL = c_int32
INT32 = c_int32
INT64 = c_int64

# Login protocol (NETDEV_LOGIN_PROTO_E)
NETDEV_LOGIN_PROTO_ONVIF = 0
NETDEV_LOGIN_PROTO_PRIVATE = 1

# Stream index (NETDEV_LIVE_STREAM_INDEX_E)
NETDEV_LIVE_STREAM_INDEX_MAIN = 0
NETDEV_LIVE_STREAM_INDEX_AUX = 1
NETDEV_LIVE_STREAM_INDEX_THIRD = 2

# Transport (NETDEV_PROTOCAL_E)
NETDEV_TRANSPROTOCAL_RTPUDP = 0
NETDEV_TRANSPROTOCAL_RTPTCP = 1

# Channel status (NETDEV_CHANNEL_STATUS_E)
NETDEV_CHL_STATUS_OFFLINE = 0
NETDEV_CHL_STATUS_ONLINE = 1
NETDEV_CHL_STATUS_UNBIND = 2

# PTZ commands (tagNETDEVPtzCmdEnum); stop variants are separate codes.
NETDEV_PTZ_IRISCLOSE_STOP = 0x0101
NETDEV_PTZ_IRISCLOSE = 0x0102
NETDEV_PTZ_IRISOPEN_STOP = 0x0103
NETDEV_PTZ_IRISOPEN = 0x0104
NETDEV_PTZ_FOCUSNEAR_STOP = 0x0201
NETDEV_PTZ_FOCUSNEAR = 0x0202
NETDEV_PTZ_FOCUSFAR_STOP = 0x0203
NETDEV_PTZ_FOCUSFAR = 0x0204
NETDEV_PTZ_ZOOMTELE_STOP = 0x0301
NETDEV_PTZ_ZOOMTELE = 0x0302
NETDEV_PTZ_ZOOMWIDE_STOP = 0x0303
NETDEV_PTZ_ZOOMWIDE = 0x0304
NETDEV_PTZ_TILTUP = 0x0402
NETDEV_PTZ_TILTDOWN = 0x0404
NETDEV_PTZ_PANRIGHT = 0x0502
NETDEV_PTZ_PANLEFT = 0x0504
NETDEV_PTZ_LEFTUP = 0x0702
NETDEV_PTZ_LEFTDOWN = 0x0704
NETDEV_PTZ_RIGHTUP = 0x0802
NETDEV_PTZ_RIGHTDOWN = 0x0804
NETDEV_PTZ_ALLSTOP = 0x0901
NETDEV_PTZ_MOVE_STOP = 0x0908
NETDEV_PTZ_ZOOM_STOP = 0x0909

# Playback control (NETDEV_PLAY_CTRL_*)
NETDEV_PLAY_CTRL_PLAY = 0
NETDEV_PLAY_CTRL_PAUSE = 1
NETDEV_PLAY_CTRL_RESUME = 2
NETDEV_PLAY_CTRL_GETPLAYTIME = 3
NETDEV_PLAY_CTRL_SETPLAYTIME = 4
NETDEV_PLAY_CTRL_GETPLAYSPEED = 5
NETDEV_PLAY_CTRL_SETPLAYSPEED = 6
NETDEV_PLAY_CTRL_SET_SINGLE_FRAME_SPEED = 7

# Record file type (NETDEV_STORE_TYPE_E); 0xFF-ish "all" is not defined in the
# header, demos pass NETDEV_STORE_TYPE_EVENT_ALL_TYPE for any-type search.
NETDEV_STORE_TYPE_COMMON = 0
NETDEV_STORE_TYPE_EVENT_ALL_TYPE = 18

# Save/download format (NETDEV_MEDIA_FILE_*)
NETDEV_MEDIA_FILE_MP4 = 0
NETDEV_MEDIA_FILE_TS = 1


class NETDEV_DEVICE_INFO_S(Structure):
    _fields_ = [
        ("dwDevType", INT32),
        ("wAlarmInPortNum", c_int16),
        ("wAlarmOutPortNum", c_int16),
        ("dwChannelNum", INT32),
        ("byRes", c_byte * 48),
    ]


class NETDEV_DEVICE_LOGIN_INFO_S(Structure):
    _fields_ = [
        ("szIPAddr", c_char * 260),      # NETDEV_LEN_260
        ("dwPort", INT32),
        ("szUserName", c_char * 132),    # NETDEV_LEN_132
        ("szPassword", c_char * 128),    # NETDEV_LEN_128
        ("dwLoginProto", INT32),         # NETDEV_LOGIN_PROTO_E
        ("dwDeviceType", INT32),         # NETDEV_DEVICE_TYPE_E, 0 = unknown/auto
        ("byRes", c_byte * 256),
    ]


class NETDEV_SELOG_INFO_S(Structure):
    _fields_ = [
        ("dwSELogCount", INT32),
        ("dwSELogTime", INT32),
        ("byRes", c_byte * 64),
    ]


class NETDEV_PREVIEWINFO_S(Structure):
    _fields_ = [
        ("dwChannelID", INT32),
        ("dwStreamType", INT32),         # NETDEV_LIVE_STREAM_INDEX_E
        ("dwLinkMode", INT32),           # NETDEV_PROTOCAL_E
        ("hPlayWnd", c_void_p),
        ("dwFluency", INT32),
        ("dwStreamMode", INT32),
        ("dwLiveMode", INT32),
        ("dwDisTributeCloud", INT32),
        ("dwallowDistribution", BOOL),
        ("dwTransType", INT32),
        ("dwStreamProtocol", INT32),
        ("byRes", c_byte * 236),
    ]


class NETDEV_VIDEO_CHL_DETAIL_INFO_S(Structure):
    _fields_ = [
        ("dwChannelID", INT32),
        ("bPtzSupported", BOOL),
        ("enStatus", INT32),             # NETDEV_CHANNEL_STATUS_E
        ("dwStreamNum", INT32),
        ("szChnName", c_char * 64),      # NETDEV_LEN_64
        ("byRes", c_byte * 4),
    ]


class NETDEV_FILECOND_S(Structure):
    _fields_ = [
        ("szFileName", c_char * 64),
        ("dwChannelID", INT32),
        ("dwStreamType", INT32),
        ("dwFileType", INT32),           # NETDEV_STORE_TYPE_E
        ("tBeginTime", INT64),           # epoch seconds
        ("tEndTime", INT64),
        ("dwRecordLocation", INT32),
        ("udwServerID", c_uint32),
        ("byRes", c_byte * 28),
    ]


class NETDEV_FINDDATA_S(Structure):
    _fields_ = [
        ("szFileName", c_char * 256),    # NETDEV_FILE_NAME_LEN
        ("tBeginTime", INT64),
        ("tEndTime", INT64),
        ("byFileType", c_byte),
        ("udwServerID", c_uint32),
        ("udwFileSize", c_uint32),
        ("dwFileType", INT32),
        ("byRes", c_byte * 159),
    ]


class NETDEV_PLAYBACKCOND_S(Structure):
    _fields_ = [
        ("dwChannelID", INT32),
        ("tBeginTime", INT64),
        ("tEndTime", INT64),
        ("dwLinkMode", INT32),
        ("hPlayWnd", c_void_p),
        ("dwFileType", INT32),
        ("dwDownloadSpeed", INT32),
        ("dwStreamMode", INT32),
        ("dwStreamIndex", INT32),
        ("dwRecordLocation", INT32),
        ("dwTransType", INT32),
        ("bCloudStorage", BOOL),
        ("bOneFrameEnable", BOOL),
        ("dwPlaySpeed", INT32),
        ("cbPlayDecodeVideoCALLBACK", c_void_p),
        ("tPlayTime", INT64),
        ("udwServerID", c_uint32),
        ("udwStreamID", c_uint32),
        ("bStreamIDEnable", BOOL),
        ("udwRelationOfTypes", c_uint32),
        ("udwPosition", c_uint32),
        ("udwSessionID", c_uint32),
        ("byRes", c_byte * 192),
    ]
