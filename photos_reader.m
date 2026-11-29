// PhotoKit bridge. All library changes go through one confirmed change request.
#import <Cocoa/Cocoa.h>
#import <Photos/Photos.h>

static NSString *imageData(PHAsset *asset, CGFloat side, BOOL cloud) {
    PHImageRequestOptions *options = [PHImageRequestOptions new];
    options.synchronous = YES;
    options.networkAccessAllowed = cloud;
    options.deliveryMode = PHImageRequestOptionsDeliveryModeHighQualityFormat;
    options.resizeMode = PHImageRequestOptionsResizeModeExact;
    __block NSString *encoded = nil;
    [[PHImageManager defaultManager] requestImageForAsset:asset targetSize:NSMakeSize(side, side)
        contentMode:PHImageContentModeAspectFit options:options resultHandler:^(NSImage *image, NSDictionary *info) {
            if (!image || info[PHImageErrorKey]) return;
            CGImageRef cg = [image CGImageForProposedRect:NULL context:nil hints:nil];
            if (!cg) return;
            NSBitmapImageRep *rep = [[NSBitmapImageRep alloc] initWithCGImage:cg];
            NSData *bytes = [rep representationUsingType:NSBitmapImageFileTypeJPEG
                                             properties:@{NSImageCompressionFactor:@0.75}];
            if (bytes) encoded = [@"data:image/jpeg;base64," stringByAppendingString:[bytes base64EncodedStringWithOptions:0]];
        }];
    return encoded;
}

static NSString *assetVersion(PHAsset *asset) {
    return [NSString stringWithFormat:@"%a", asset.modificationDate.timeIntervalSinceReferenceDate];
}

static BOOL deletable(PHAsset *asset) {
    return asset && !asset.hidden && asset.mediaType == PHAssetMediaTypeImage
        && [asset canPerformEditOperation:PHAssetEditOperationDelete];
}

static NSDictionary *photoRow(PHAsset *asset, BOOL allowCloudThumbnail) {
    NSString *filename = [PHAssetResource assetResourcesForAsset:asset].firstObject.originalFilename ?: @"Photo";
    NSMutableDictionary *row = [@{@"name":filename, @"id":asset.localIdentifier,
        @"canDelete":@(deletable(asset)), @"version":assetVersion(asset),
        @"width":@(asset.pixelWidth), @"height":@(asset.pixelHeight)} mutableCopy];
    if (asset.creationDate) row[@"date"] = @(asset.creationDate.timeIntervalSince1970);
    NSString *thumb = imageData(asset, 256, allowCloudThumbnail);
    if (thumb) row[@"thumbnail"] = thumb;
    return row;
}

static NSDictionary *reviewOrDelete(BOOL commit) {
    NSData *data = NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
    if (!data.length || data.length > 128 * 1024) return @{@"message":@"Invalid photo selection."};
    id entries = [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
    if (![entries isKindOfClass:NSArray.class] || ![entries count] || [entries count] > 24)
        return @{@"message":@"Invalid batch size."};
    NSMutableArray *ids = [NSMutableArray array];
    for (id entry in entries) {
        if (commit && ![entry isKindOfClass:NSDictionary.class]) return @{@"message":@"Missing review."};
        id key = commit ? entry[@"id"] : entry;
        if (![key isKindOfClass:NSString.class] || ![key length] || [ids containsObject:key])
            return @{@"message":@"Invalid asset identifier."};
        [ids addObject:key];
    }
    PHFetchResult *found = [PHAsset fetchAssetsWithLocalIdentifiers:ids options:nil];
    NSMutableDictionary *byId = [NSMutableDictionary dictionary];
    for (PHAsset *asset in found) byId[asset.localIdentifier] = asset;
    NSMutableArray *rows = [NSMutableArray array];
    for (NSUInteger i=0; i<ids.count; i++) {
        @autoreleasepool {
            NSString *key = ids[i];
            PHAsset *asset = byId[key];
            if (commit) {
                if (!deletable(asset) || ![assetVersion(asset) isEqual:entries[i][@"version"]])
                    return @{@"message":@"A marked photo changed or is unavailable. Review the batch again."};
            } else if (asset && !asset.hidden && asset.mediaType == PHAssetMediaTypeImage) {
                [rows addObject:photoRow(asset, YES)];
            } else {
                [rows addObject:@{@"id":key, @"name":@"Unavailable photo", @"canDelete":@NO}];
            }
        }
    }
    if (!commit) return @{@"state":@"ready", @"rows":rows};
    NSError *error = nil;
    BOOL success = [[PHPhotoLibrary sharedPhotoLibrary] performChangesAndWait:^{
        [PHAssetChangeRequest deleteAssets:found];
    } error:&error];
    if (!success) return @{@"message":error.localizedDescription ?: @"Apple Photos declined the deletion."};
    return @{@"deleted":ids};
}

static NSDictionary *readLibrary(NSArray<NSString *> *args) {
    NSString *action = args[1];
    __block PHAuthorizationStatus status = [PHPhotoLibrary authorizationStatusForAccessLevel:PHAccessLevelReadWrite];
    if ([action isEqual:@"connect"] && status == PHAuthorizationStatusNotDetermined) {
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        [PHPhotoLibrary requestAuthorizationForAccessLevel:PHAccessLevelReadWrite handler:^(PHAuthorizationStatus response) {
            status = response;
            dispatch_semaphore_signal(done);
        }];
        if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 70 * NSEC_PER_SEC)))
            return @{@"state":@"pending"};
    }
    if (status != PHAuthorizationStatusAuthorized && status != PHAuthorizationStatusLimited)
        return @{@"state":status == PHAuthorizationStatusNotDetermined ? @"permission" : @"denied"};
    if ([action isEqual:@"status"] || [action isEqual:@"connect"]) return @{@"state":@"ready"};
    if ([action isEqual:@"review"] || [action isEqual:@"delete"])
        return reviewOrDelete([action isEqual:@"delete"]);
    if ([action isEqual:@"image"] && args.count == 3) {
        PHAsset *asset = [PHAsset fetchAssetsWithLocalIdentifiers:@[args[2]] options:nil].firstObject;
        if (!asset || asset.mediaType != PHAssetMediaTypeImage) return @{@"message":@"Photo unavailable."};
        NSString *preview = imageData(asset, 1280, YES);
        return preview ? @{@"image":preview} : @{@"message":@"Photos could not load this image. Check iCloud connectivity on the Mac."};
    }
    if (![action isEqual:@"list"] || args.count != 3) return @{@"message":@"Unknown Photos request."};
    PHFetchOptions *options = [PHFetchOptions new];
    options.sortDescriptors = @[[NSSortDescriptor sortDescriptorWithKey:@"creationDate" ascending:NO]];
    PHFetchResult<PHAsset *> *assets = [PHAsset fetchAssetsWithMediaType:PHAssetMediaTypeImage options:options];
    NSUInteger start = MIN((NSUInteger)MAX(args[2].integerValue, 0), assets.count);
    NSMutableArray *rows = [NSMutableArray array];
    for (NSUInteger i = start; i < MIN(start+12, assets.count); ++i) {
        @autoreleasepool {
            PHAsset *asset = assets[i];
            [rows addObject:photoRow(asset, NO)];
        }
    }
    return @{@"state":@"ready", @"rows":rows, @"total":@(assets.count), @"offset":@(start)};
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc < 2) return 2;
        NSDictionary *response = readLibrary(NSProcessInfo.processInfo.arguments);
        NSData *json = [NSJSONSerialization dataWithJSONObject:response options:0 error:NULL];
        if (!json) return 1;
        fwrite(json.bytes, 1, json.length, stdout);
    }
    return 0;
}
